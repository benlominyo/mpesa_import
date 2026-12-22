"""Relabel transactions already in the ledger through the guarded workbook writer."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

from openpyxl import load_workbook
from openpyxl.utils.cell import get_column_letter, range_boundaries

from .guarded_write import append_table_rows, guarded_workbook_write
from .labels import approve_classification, validate_import_assignment
from .models import ApplyResult, ValidationIssue, WorkbookSnapshot
from .operations import _alias_matches_description, _normalized_alias_pattern
from .taxonomy import ClassificationAssignment, MerchantAlias, TransactionLabel, taxonomy_fingerprint
from .taxonomy_additions import (
    TaxonomyAdditions,
    additions_round_trip_issues,
    merged_registries,
    validate_additions,
    write_additions,
)
from .workbook import is_workbook_locked, read_snapshot, workbook_fingerprint

MAX_LABEL_CHANGES = 5000
LABEL_HEADERS = ("Transaction ID", "Dimension", "Label ID", "Assignment Method", "Review Status")
ALIAS_HEADERS = ("Alias ID", "Merchant ID", "Normalized Pattern", "Match Type", "Active")

_MESSAGES = {
    "stale_change": "The workbook changed after these choices were loaded.",
    "unknown_transaction": "A change refers to a transaction that is not in the workbook.",
    "duplicate_change": "A transaction appears more than once in the change set.",
    "too_many_changes": "Too many label changes in one request.",
    "no_changes": "There are no changes to apply.",
    "invalid_merchant_alias": "The transaction has no usable description for a Merchant.",
    "confirmation_required": "The owner must confirm before the workbook is changed.",
    "workbook_locked": "Workbook is open or held by another writer.",
    "unsupported_feature": "Macro-enabled workbooks are not supported.",
    "label_round_trip_failed": "Label changes did not survive temporary workbook validation.",
    "alias_round_trip_failed": "Merchant aliases did not survive temporary workbook validation.",
}


@dataclass(frozen=True)
class LabelChange:
    transaction_id: str
    purpose_leaf_id: str
    flow_id: str | None
    tag_ids: tuple[str, ...]
    merchant_id: str | None


@dataclass(frozen=True)
class LabelChangeSet:
    source_fingerprint: str
    taxonomy_fingerprint: str
    additions: TaxonomyAdditions
    changes: tuple[LabelChange, ...]


def _issue(code: str) -> ValidationIssue:
    return ValidationIssue(code, _MESSAGES[code])


def resolve_merchant_alias(
    normalized_description: str,
    merchant_id: str,
    existing: Sequence[MerchantAlias],
    proposed: dict[str, MerchantAlias],
    seed: str,
) -> tuple[MerchantAlias | None, bool, ValidationIssue | None]:
    """Return (alias to expect, whether to write it, issue). The caller records written aliases in `proposed`."""
    matching_aliases = [
        alias for alias in existing
        if _alias_matches_description(alias, normalized_description)
    ]
    if matching_aliases:
        reusable = [
            alias for alias in matching_aliases
            if alias.match_type == "exact"
            and _normalized_alias_pattern(alias.normalized_pattern) == normalized_description
            and alias.merchant_id == merchant_id
        ]
        if len(matching_aliases) == 1 and len(reusable) == 1:
            return reusable[0], False, None
        return None, False, ValidationIssue(
            "merchant_alias_conflict",
            "Approved merchant choice conflicts with an active alias",
        )

    prior = proposed.get(normalized_description)
    if prior is not None:
        if prior.merchant_id != merchant_id:
            return None, False, ValidationIssue(
                "merchant_alias_conflict",
                "Approved merchant choices conflict for the same normalized description",
            )
        return prior, False, None

    alias_uuid = uuid.uuid5(uuid.NAMESPACE_URL, f"{seed}|{merchant_id}|{normalized_description}")
    alias = MerchantAlias(
        alias_id=f"alias_{alias_uuid.hex}",
        merchant_id=merchant_id,
        normalized_pattern=normalized_description,
        match_type="exact",
        active=True,
    )
    existing_by_id = {record.alias_id: record for record in existing}
    existing_id_record = existing_by_id.get(alias.alias_id)
    if existing_id_record is not None and existing_id_record != alias:
        return None, False, ValidationIssue(
            "merchant_alias_conflict",
            "Generated merchant alias ID conflicts with an existing alias",
        )
    return alias, True, None


@dataclass(frozen=True)
class _Plan:
    snapshot: WorkbookSnapshot
    new_labels: tuple[TransactionLabel, ...]
    aliases_to_write: tuple[MerchantAlias, ...]
    expected_aliases: tuple[MerchantAlias, ...]


def _evaluate(workbook_path: Path, change_set: LabelChangeSet) -> tuple[tuple[ValidationIssue, ...], _Plan | None]:
    changes, additions = change_set.changes, change_set.additions
    has_additions = bool(additions.nodes or additions.merchants)
    if len(changes) > MAX_LABEL_CHANGES:
        return (_issue("too_many_changes"),), None
    if not changes and not has_additions:
        return (_issue("no_changes"),), None
    if not workbook_path.exists() or workbook_fingerprint(workbook_path) != change_set.source_fingerprint:
        return (_issue("stale_change"),), None
    snapshot = read_snapshot(workbook_path)
    if taxonomy_fingerprint(snapshot.taxonomy_nodes, snapshot.merchant_aliases) != change_set.taxonomy_fingerprint:
        return (_issue("stale_change"),), None
    registry_errors = tuple(issue for issue in snapshot.issues if issue.severity == "error")
    if registry_errors:
        return registry_errors, None

    issues: list[ValidationIssue] = []
    if has_additions:
        issues.extend(validate_additions(additions, snapshot))
    nodes, merchants = merged_registries(snapshot, additions)
    descriptions = {
        row.transaction_id: row.description for row in snapshot.transactions if row.transaction_id
    }
    seen: set[str] = set()
    labels: list[TransactionLabel] = []
    aliases_to_write: list[MerchantAlias] = []
    expected_aliases: list[MerchantAlias] = []
    proposed: dict[str, MerchantAlias] = {}

    for change in changes:
        transaction_id = change.transaction_id
        if not isinstance(transaction_id, str) or transaction_id not in descriptions:
            issues.append(_issue("unknown_transaction"))
            continue
        if transaction_id in seen:
            issues.append(_issue("duplicate_change"))
            continue
        seen.add(transaction_id)

        assignment = ClassificationAssignment(
            transaction_id=transaction_id,
            flow_id=change.flow_id,
            purpose_leaf_id=change.purpose_leaf_id,
            tag_ids=change.tag_ids,
            merchant_id=change.merchant_id,
            assignment_method="manual",
            confidence=1.0,
            rationale="Explicit owner decision",
            review_status="owner-approved",
        )
        assignment_issues = validate_import_assignment(assignment, nodes, merchants)
        if assignment_issues:
            issues.extend(assignment_issues)
            continue
        labels.extend(approve_classification(transaction_id, assignment))
        if change.merchant_id is None:
            continue

        normalized = _normalized_alias_pattern(descriptions[transaction_id])
        if not normalized:
            issues.append(_issue("invalid_merchant_alias"))
            continue
        alias, write_alias, alias_issue = resolve_merchant_alias(
            normalized, change.merchant_id, snapshot.merchant_aliases, proposed, transaction_id,
        )
        if alias_issue is not None:
            issues.append(alias_issue)
            continue
        if write_alias:
            proposed[normalized] = alias
            aliases_to_write.append(alias)
        expected_aliases.append(alias)

    if issues:
        return tuple(issues), None
    return (), _Plan(snapshot, tuple(labels), tuple(aliases_to_write), tuple(expected_aliases))


def check_label_changes(workbook_path: Path, change_set: LabelChangeSet) -> tuple[ValidationIssue, ...]:
    """Validate a label change set. Writes nothing."""
    return _evaluate(Path(workbook_path), change_set)[0]


def _replace_label_rows(workbook, replace_ids: set[str], new_rows: Sequence[Mapping[str, object]]) -> None:
    """Drop body rows for replace_ids, keep the rest in order, append new_rows, and resize the table."""
    sheet = workbook["Transaction Labels"]
    table = sheet.tables["TransactionLabelsTable"]
    min_col, header_row, max_col, end_row = range_boundaries(table.ref)
    columns = range(min_col, max_col + 1)
    if tuple(sheet.cell(header_row, column).value for column in columns) != LABEL_HEADERS:
        raise ValueError("Classification table headers do not match the supported schema")

    body = [
        tuple(sheet.cell(row, column).value for column in columns)
        for row in range(header_row + 1, end_row + 1)
    ]
    # Match the snapshot reader, which strips Transaction IDs.
    kept = [values for values in body if str(values[0] or "").strip() not in replace_ids]
    new_body = kept + [tuple(record[header] for header in LABEL_HEADERS) for record in new_rows]
    new_end = header_row + len(new_body)

    used_columns = max(sheet.max_column, max_col)
    if any(
        sheet.cell(row, column).value is not None
        for row in range(end_row + 1, new_end + 1)
        for column in range(1, used_columns + 1)
    ):
        raise ValueError("Classification table cannot be safely extended")

    for row, values in enumerate(new_body, start=header_row + 1):
        for column, value in zip(columns, values):
            sheet.cell(row, column).value = value
    for row in range(new_end + 1, end_row + 1):
        for column in columns:
            sheet.cell(row, column).value = None
    # An empty body leaves a header-only ref, as template.py creates it.
    table.ref = f"{get_column_letter(min_col)}{header_row}:{get_column_letter(max_col)}{new_end}"


def apply_label_changes(workbook_path: Path, change_set: LabelChangeSet, *, confirmed: bool) -> ApplyResult:
    workbook_path = Path(workbook_path)
    if not confirmed:
        return ApplyResult(False, "Label changes require explicit confirmation", (_issue("confirmation_required"),))

    issues, plan = _evaluate(workbook_path, change_set)
    if issues:
        return ApplyResult(False, "Label changes are invalid", issues)
    assert plan is not None
    if workbook_path.suffix.lower() == ".xlsm":
        return ApplyResult(False, "Unsupported workbook feature", (_issue("unsupported_feature"),))
    if is_workbook_locked(workbook_path):
        return ApplyResult(False, "Workbook is locked", (_issue("workbook_locked"),))

    changed_ids = {change.transaction_id for change in change_set.changes}
    additions = change_set.additions

    def write(source: Path, temp: Path) -> None:
        workbook = load_workbook(source, data_only=False)
        try:
            write_additions(workbook, additions)
            if changed_ids:
                _replace_label_rows(workbook, changed_ids, [
                    dict(zip(LABEL_HEADERS, (
                        label.transaction_id, label.dimension, label.label_id,
                        label.assignment_method, label.review_status,
                    )))
                    for label in plan.new_labels
                ])
            append_table_rows(
                workbook, "Merchant Aliases", "MerchantAliasesTable", ALIAS_HEADERS,
                [
                    dict(zip(ALIAS_HEADERS, (
                        alias.alias_id, alias.merchant_id, alias.normalized_pattern,
                        alias.match_type, alias.active,
                    )))
                    for alias in plan.aliases_to_write
                ],
            )
            workbook.save(temp)
        finally:
            workbook.close()

    def verify(post: WorkbookSnapshot) -> list[ValidationIssue]:
        found: list[ValidationIssue] = []
        post_changed = sorted(
            (l for l in post.transaction_labels if l.transaction_id in changed_ids), key=repr
        )
        pre_unchanged = [l for l in plan.snapshot.transaction_labels if l.transaction_id not in changed_ids]
        post_unchanged = [l for l in post.transaction_labels if l.transaction_id not in changed_ids]
        if post_changed != sorted(plan.new_labels, key=repr) or post_unchanged != pre_unchanged:
            found.append(_issue("label_round_trip_failed"))
        written_aliases = set(post.merchant_aliases)
        if any(alias not in written_aliases for alias in plan.expected_aliases):
            found.append(_issue("alias_round_trip_failed"))
        found.extend(additions_round_trip_issues(additions, post))
        return found

    result = guarded_workbook_write(
        workbook_path,
        change_set.source_fingerprint,
        write=write,
        verify=verify,
        audit={
            "operation": "label_changes",
            "row_count": len(change_set.changes),
            "new_entry_count": len(additions.nodes) + len(additions.merchants),
        },
    )
    if [issue.code for issue in result.issues] == ["stale_fingerprint"]:
        return ApplyResult(False, result.message, (_issue("stale_change"),), result.backup_path)
    return result
