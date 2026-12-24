"""Compose previews and guarded apply operations for ledger workbooks."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, replace
from datetime import date, datetime, time
from pathlib import Path
from typing import Callable, Iterable, Mapping, Sequence

from openpyxl import load_workbook
from openpyxl.cell import MergedCell

from .categories import CategoryRule, suggest_category
from .models import (
    ApplyResult,
    ChangePreview,
    ClassificationSuggestion,
    DuplicateCandidate,
    LedgerEdit,
    LedgerTransaction,
    ImportDecision,
    RowProposal,
    ValidationIssue,
    WorkbookSnapshot,
)
from .classification import ModelBundle, build_reviewed_dataset, fit_local_classifiers, recommend_classification
from .statement import parse_statement
from .taxonomy import (
    ClassificationAssignment,
    ClassifierPolicy,
    MerchantAlias,
    TransactionLabel,
    taxonomy_fingerprint,
)
from .guarded_write import WORKBOOK_LOCKED_MESSAGE, append_table_rows, guarded_workbook_write
from .taxonomy_additions import (
    TaxonomyAdditions,
    additions_round_trip_issues,
    merged_registries,
    validate_additions,
    write_additions,
)
from .labels import approve_classification, validate_import_assignment
from .schema import inspect_schema, parse_ledger_date
from .workbook import is_workbook_locked, read_snapshot, workbook_fingerprint


def _issue(code: str, message: str, sheet: str | None = None, coordinate: str | None = None) -> ValidationIssue:
    return ValidationIssue(code=code, message=message, sheet=sheet, coordinate=coordinate)


def preview_edits(workbook_path: Path, edits: Sequence[LedgerEdit]) -> ChangePreview:
    """Build an edit preview without changing the workbook."""
    workbook_path = Path(workbook_path)
    snapshot = read_snapshot(workbook_path)
    issues: list[ValidationIssue] = list(snapshot.issues)
    proposals: list[RowProposal] = []

    if workbook_path.suffix.lower() == ".xlsm":
        issues.append(_issue("unsupported_feature", "Macro-enabled workbooks are not supported for writes"))

    for edit in edits:
        if edit.source_sheet not in [t.source_sheet for t in snapshot.transactions]:
            issues.append(_issue("source_row_not_found", f"Source row was not found: {edit.source_sheet}!{edit.source_row}", sheet=edit.source_sheet, coordinate=f"{edit.source_sheet}!{edit.source_row}"))
            continue

        transaction = next((t for t in snapshot.transactions if t.source_sheet == edit.source_sheet and t.source_row == edit.source_row), None)
        if transaction is None:
            issues.append(_issue("source_row_not_found", f"Source row was not found: {edit.source_sheet}!{edit.source_row}", sheet=edit.source_sheet, coordinate=f"{edit.source_sheet}!{edit.source_row}"))
            continue
        if edit.source_sheet and f"{edit.source_sheet}!G{edit.source_row}" in snapshot.formula_managed_cells:
            issues.append(_issue("formula_managed_edit", "Formula-managed Balance cells cannot be edited", sheet=edit.source_sheet, coordinate=f"{edit.source_sheet}!G{edit.source_row}"))

        before = {
            "Month": transaction.month,
            "Date": transaction.date,
            "Description": transaction.description,
            "Category": transaction.category,
            "Income": transaction.income,
            "Expenses": transaction.expenses,
            "Balance": transaction.balance,
        }
        after = dict(before)
        allowed = {"Date", "Description", "Category", "Income", "Expenses"}
        for field, value in edit.changes.items():
            if field not in allowed:
                issues.append(_issue("readonly_field_edit", f"Field cannot be edited: {field}", sheet=edit.source_sheet, coordinate=f"{edit.source_sheet}!{edit.source_row}"))
                continue
            if field == "Category" and value not in snapshot.category_choices:
                issues.append(_issue("invalid_category", f"Category is absent from workbook vocabulary: {value}", sheet=edit.source_sheet))
            after[field] = value

        proposals.append(RowProposal(
            destination_sheet=edit.source_sheet,
            destination_row=edit.source_row,
            before=before,
            after=after,
        ))

    if not edits:
        issues.append(_issue("no_changes", "The preview contains no ledger changes"))

    return ChangePreview(
        source_fingerprint=snapshot.fingerprint_sha256,
        row_proposals=tuple(proposals),
        issues=tuple(issues),
    )


def _ledger_date_text(value: object) -> str:
    parsed = parse_ledger_date(value)
    return parsed.isoformat() if parsed else ""


ledger_date_text = _ledger_date_text


def fit_review_model(snapshot: WorkbookSnapshot) -> ModelBundle | None:
    """Refit the local model in memory from owner-approved labels; None if there are none."""
    dataset = build_reviewed_dataset(snapshot)
    return None if dataset.empty else fit_local_classifiers(dataset, random_state=42)


def _row_suggestion(
    recommendation: ClassificationAssignment, model: ModelBundle | None,
) -> tuple[ClassificationSuggestion | None, str | None]:
    """Turn a pending recommendation into exactly one of (suggestion, abstention reason)."""
    if not recommendation.purpose_leaf_id and not recommendation.merchant_id:
        return None, (recommendation.rationale or "No suggestion is available for this row.")[:300]
    support: dict[str, int] = {}
    if model is not None and recommendation.purpose_leaf_id in model.purpose_support:
        support["purpose"] = int(model.purpose_support[recommendation.purpose_leaf_id])
    return ClassificationSuggestion(
        purpose_leaf_id=recommendation.purpose_leaf_id,
        flow_id=recommendation.flow_id,
        tag_ids=tuple(recommendation.tag_ids),
        merchant_id=recommendation.merchant_id,
        assignment_method="approved_rule" if recommendation.assignment_method == "approved_rule" else "model",
        confidence=recommendation.confidence,
        rationale=recommendation.rationale[:300],
        support_by_facet=support,
    ), None


row_suggestion = _row_suggestion


def preview_import(
    source_pdf: Path,
    workbook_path: Path,
    rules: Sequence[CategoryRule] = (),
    password_provider: Callable[[], str] | None = None,
    *,
    policy: ClassifierPolicy | None = None,
    include_suggestions: bool = True,
) -> ChangePreview:
    """Build a review-only import preview for one explicitly selected PDF.

    Each row carries either a pending ``suggestion`` or an ``abstention_reason``.
    ``classification`` stays ``None`` until an owner decision is resolved.
    """
    source_pdf = Path(source_pdf)
    workbook_path = Path(workbook_path)
    snapshot = read_snapshot(workbook_path)
    issues: list[ValidationIssue] = list(snapshot.issues)

    if workbook_path.suffix.lower() == ".xlsm":
        issues.append(_issue("unsupported_feature", "Macro-enabled workbooks are not supported for writes"))

    parsed = parse_statement(source_pdf, password_provider=password_provider)
    issues.extend(parsed.issues)

    proposals: list[RowProposal] = []
    duplicates: list[DuplicateCandidate] = []

    if not snapshot.fingerprint_sha256:
        issues.append(_issue("missing_workbook", f"Workbook not found: {workbook_path}"))

    model: ModelBundle | None = None
    if include_suggestions and parsed.accepted_transactions:
        model = fit_review_model(snapshot)

    known_ids = {existing.transaction_id for existing in snapshot.transactions if existing.transaction_id}
    existing_by_date: dict[str, list[LedgerTransaction]] = {}
    for existing in snapshot.transactions:
        existing_by_date.setdefault(_ledger_date_text(existing.date), []).append(existing)

    for transaction in parsed.accepted_transactions:
        timestamp = transaction.timestamp
        period = timestamp.strftime("%Y-%m")
        month = period if period in snapshot.month_sheets else timestamp.strftime("%B")
        year_month_name = f"{timestamp.year}-{timestamp.strftime('%b')}"
        if year_month_name in snapshot.month_sheets:
            month = year_month_name

        if month not in snapshot.month_sheets:
            issues.append(_issue(
                "missing_month_sheet",
                f"Import requires an existing month sheet: {month}",
                sheet=month,
            ))

        suggestion = suggest_category(
            transaction.description,
            rules,
            snapshot.category_choices,
        )
        # The legacy Category column remains an audit/display field. New
        # taxonomy imports are gated by an owner-approved Purpose below, so
        # absence of an old-category rule must not make that review path
        # impossible. Keep the legacy cell blank rather than guessing.

        income = abs(transaction.paid_in) if transaction.paid_in is not None else None
        expenses = abs(transaction.withdrawn) if transaction.withdrawn is not None else None

        hint: ClassificationSuggestion | None = None
        abstention_reason: str | None = None
        if include_suggestions:
            hint, abstention_reason = _row_suggestion(recommend_classification(
                transaction.description,
                taxonomy=snapshot.taxonomy_nodes,
                aliases=snapshot.merchant_aliases,
                model=model,
                policy=policy or ClassifierPolicy(),
            ), model)
        receipt = (transaction.receipt_number or "").strip()
        # A receipt is stable across workbook edits; the charge row sharing it differs by description and amount.
        id_source = (
            f"mpesa|{receipt.casefold()}|{transaction.description}|{income}|{expenses}" if receipt
            else f"{snapshot.fingerprint_sha256}|{timestamp.isoformat()}|{transaction.description}|{income}|{expenses}"
        )
        transaction_id = str(uuid.uuid5(uuid.NAMESPACE_URL, id_source))

        duplicate_evidence: list[str] = []
        same_receipt = [
            existing for existing in snapshot.transactions
            if receipt and (existing.receipt_number or "").casefold() == receipt.casefold()
        ]
        if any(_same_amount(existing.income, income) and _same_amount(existing.expenses, expenses) for existing in same_receipt):
            duplicate_evidence.append("receipt")
        elif transaction_id in known_ids:
            # Imported before and edited in Excel since: same ID, so it must be reviewed, or Apply would reject the batch.
            duplicate_evidence.append("transaction id")
        for existing in existing_by_date.get(timestamp.strftime("%Y-%m-%d"), ()):
            if duplicate_evidence or (receipt and existing.receipt_number):
                # Two different receipts are two different transactions.
                continue
            matched: list[str] = []
            if existing.description.casefold() == transaction.description.casefold():
                matched.append("description")
            if existing.income is not None and income is not None and abs(existing.income - income) < 0.005:
                matched.append("income")
            if existing.expenses is not None and expenses is not None and abs(existing.expenses - expenses) < 0.005:
                matched.append("expense")
            if matched:
                duplicate_evidence.append("date")
                duplicate_evidence.extend(matched)

        proposal_index = len(proposals)
        is_duplicate = bool(duplicate_evidence)
        if is_duplicate:
            issues.append(_issue(
                "duplicate_review_required",
                f"Duplicate candidate requires an import/skip decision (evidence: {', '.join(dict.fromkeys(duplicate_evidence))})",
            ))

        proposals.append(RowProposal(
            destination_sheet=month,
            destination_row=0,
            before={},
            after={
                "Month": month,
                "Date": timestamp,
                "Description": transaction.description,
                "Category": suggestion.category,
                "Income": income,
                "Expenses": expenses,
                "Balance": transaction.balance,
                "Receipt No": transaction.receipt_number,
                "Transaction ID": transaction_id,
            },
            suggestion=hint,
            abstention_reason=abstention_reason,
            category_rationale=suggestion.reason,
            duplicate_candidate=is_duplicate,
        ))
        if is_duplicate:
            duplicates.append(DuplicateCandidate(
                receipt_number=transaction.receipt_number,
                evidence=", ".join(dict.fromkeys(duplicate_evidence)),
                proposal_index=proposal_index,
            ))

    return ChangePreview(
        source_fingerprint=snapshot.fingerprint_sha256,
        row_proposals=tuple(proposals),
        duplicate_candidates=tuple(duplicates),
        issues=tuple(issues),
        taxonomy_fingerprint=taxonomy_fingerprint(snapshot.taxonomy_nodes, snapshot.merchant_aliases),
    )


def resolve_import_decisions(
    preview: ChangePreview,
    decisions: Sequence[ImportDecision],
    additions: TaxonomyAdditions | None = None,
) -> ChangePreview:
    """Stage explicit owner decisions into a new immutable preview."""
    if not preview.taxonomy_fingerprint:
        return preview

    proposals = list(preview.row_proposals)
    duplicates = list(preview.duplicate_candidates)
    left_out = set(preview.left_out_indexes)
    for decision in decisions:
        index = decision.proposal_index
        if index is None and decision.transaction_id:
            matches = [i for i, proposal in enumerate(proposals) if proposal.after.get("Transaction ID") == decision.transaction_id]
            index = matches[0] if len(matches) == 1 else None
        if index is not None and 0 <= index < len(proposals):
            if decision.left_out:
                left_out.add(index)
            else:
                left_out.discard(index)
    for decision in decisions:
        if decision.duplicate_decision in {"import", "skip"}:
            index = decision.proposal_index
            if index is None and decision.transaction_id:
                matches = [i for i, candidate in enumerate(duplicates) if proposal_index_matches_candidate(preview, candidate, decision.transaction_id)]
                index = matches[0] if len(matches) == 1 else None
            if index is not None:
                for candidate_index, candidate in enumerate(duplicates):
                    if candidate.proposal_index == index:
                        duplicates[candidate_index] = DuplicateCandidate(
                            candidate.receipt_number,
                            candidate.evidence,
                            candidate.proposal_index,
                            decision.duplicate_decision,
                        )

    for decision in decisions:
        index = decision.proposal_index
        if index is None and decision.transaction_id:
            proposal_matches = [i for i, proposal in enumerate(proposals) if proposal.after.get("Transaction ID") == decision.transaction_id]
            index = proposal_matches[0] if len(proposal_matches) == 1 else None
        if index is None or index < 0 or index >= len(proposals):
            continue
        if not decision.owner_approved:
            # An explicit decision without approval withdraws any earlier one, so the row is not written.
            proposals[index] = replace(proposals[index], approved=None, classification=None)
            continue

        proposal = proposals[index]
        assignment = ClassificationAssignment(
            decision.transaction_id or str(proposal.after.get("Transaction ID") or ""),
            decision.flow_id,
            decision.purpose_leaf_id,
            tuple(decision.tag_ids),
            decision.merchant_id,
            "manual",
            1.0,
            "Explicit owner decision",
            "owner-approved",
        )
        proposals[index] = RowProposal(
            proposal.destination_sheet,
            proposal.destination_row,
            before=proposal.before,
            after=proposal.after,
            category_rationale=proposal.category_rationale,
            duplicate_candidate=proposal.duplicate_candidate,
            approved=True,
            classification=assignment,
        )

    return ChangePreview(
        source_fingerprint=preview.source_fingerprint,
        row_proposals=tuple(proposals),
        duplicate_candidates=tuple(duplicates),
        issues=preview.issues,
        taxonomy_fingerprint=preview.taxonomy_fingerprint,
        taxonomy_additions=preview.taxonomy_additions if additions is None else additions,
        left_out_indexes=frozenset(left_out),
    )


def _normalized_alias_pattern(description: object) -> str:
    if not isinstance(description, str):
        return ""
    return re.sub(r"[^a-z0-9]+", " ", description.casefold()).strip()


normalized_alias_pattern = _normalized_alias_pattern


def _alias_matches_description(alias: MerchantAlias, normalized_description: str) -> bool:
    if not alias.active:
        return False
    pattern = _normalized_alias_pattern(alias.normalized_pattern)
    if not pattern:
        return False
    if alias.match_type == "exact":
        return normalized_description == pattern
    if alias.match_type == "prefix":
        return normalized_description.startswith(pattern)
    return False


alias_matches_description = _alias_matches_description


def _prepare_import_metadata(
    applicable_rows: Sequence[RowProposal],
    snapshot: WorkbookSnapshot,
    additions: TaxonomyAdditions,
) -> tuple[
    tuple[ValidationIssue, ...],
    tuple[TransactionLabel, ...],
    tuple[MerchantAlias, ...],
    tuple[MerchantAlias, ...],
]:
    """Validate row assignments and prepare normalized label/alias records."""
    from .label_changes import resolve_merchant_alias  # lazy: label_changes imports this module

    issues: list[ValidationIssue] = []
    nodes, merchants = merged_registries(snapshot, additions)
    labels: list[TransactionLabel] = []
    aliases_to_write: list[MerchantAlias] = []
    expected_aliases: list[MerchantAlias] = []
    known_transaction_ids = {
        row.transaction_id for row in snapshot.transactions if row.transaction_id
    }
    seen_transaction_ids: set[str] = set()
    proposed_aliases: dict[str, MerchantAlias] = {}

    for proposal in applicable_rows:
        assignment = proposal.classification
        if not isinstance(assignment, ClassificationAssignment):
            issues.append(_issue(
                "purpose_review_required",
                "Every non-skipped import row requires a valid owner-approved Purpose",
            ))
            continue

        transaction_id = proposal.after.get("Transaction ID")
        if (
            not isinstance(transaction_id, str)
            or not transaction_id.strip()
            or transaction_id != transaction_id.strip()
            or assignment.transaction_id != transaction_id
        ):
            issues.append(_issue(
                "classification_transaction_mismatch",
                "Import classification must match the proposed transaction ID",
            ))
            continue
        if transaction_id in known_transaction_ids or transaction_id in seen_transaction_ids:
            issues.append(_issue(
                "duplicate_transaction_id",
                "A row is already in the ledger or repeated in this import; choose Skip for rows already imported",
            ))
            continue
        seen_transaction_ids.add(transaction_id)

        assignment_issues = validate_import_assignment(
            assignment,
            nodes,
            merchants,
        )
        issues.extend(assignment_issues)
        if assignment_issues:
            continue

        labels.extend(approve_classification(transaction_id, assignment))
        if assignment.merchant_id is None:
            continue

        normalized_description = _normalized_alias_pattern(proposal.after.get("Description"))
        if not normalized_description:
            issues.append(_issue(
                "invalid_merchant_alias",
                "Approved merchant choice has no usable normalized description",
            ))
            continue

        alias, write_alias, alias_issue = resolve_merchant_alias(
            normalized_description,
            assignment.merchant_id,
            snapshot.merchant_aliases,
            proposed_aliases,
            transaction_id,
        )
        if alias_issue is not None:
            issues.append(alias_issue)
            continue
        if write_alias:
            proposed_aliases[normalized_description] = alias
            aliases_to_write.append(alias)
        expected_aliases.append(alias)

    return tuple(issues), tuple(labels), tuple(aliases_to_write), tuple(expected_aliases)


@dataclass(frozen=True)
class _ApplyPlan:
    """Decisions made before any file is touched; the write and swap steps only carry them out."""

    applicable_rows: tuple[RowProposal, ...]
    new_labels: tuple[TransactionLabel, ...]
    aliases_to_write: tuple[MerchantAlias, ...]
    expected_aliases: tuple[MerchantAlias, ...]
    header_rows: Mapping[str, int]


def _validate_apply_request(workbook_path: Path, preview: ChangePreview) -> tuple[ApplyResult | None, _ApplyPlan | None]:
    """Run every check that needs no lock and changes no file.

    Returns (blocking_result, None) or (None, plan). The plan is everything the write step needs.
    """
    if workbook_path.exists() and workbook_fingerprint(workbook_path) != preview.source_fingerprint:
        issue = _issue("stale_fingerprint", "Workbook changed after preview")
        return (ApplyResult(False, "Stale workbook preview", (issue,)), None)


    snapshot = None

    left_out_indexes = set(preview.left_out_indexes)
    duplicate_decisions: dict[int, str] = {}
    invalid_duplicate_decision = False
    for candidate in preview.duplicate_candidates:
        index = candidate.proposal_index
        if index in left_out_indexes:
            continue
        if (
            not isinstance(index, int)
            or isinstance(index, bool)
            or index < 0
            or index >= len(preview.row_proposals)
            or not isinstance(candidate.decision, str)
            or candidate.decision not in {"import", "skip"}
        ):
            invalid_duplicate_decision = True
            continue
        prior = duplicate_decisions.get(index)
        if prior is not None and prior != candidate.decision:
            invalid_duplicate_decision = True
        duplicate_decisions[index] = candidate.decision

    unreviewed_duplicate_rows = {
        index for index, proposal in enumerate(preview.row_proposals)
        if proposal.duplicate_candidate and index not in duplicate_decisions and index not in left_out_indexes
    }
    skipped_indexes = {
        index for index, decision in duplicate_decisions.items() if decision == "skip"
    } | left_out_indexes
    applicable_rows = [proposal for index, proposal in enumerate(preview.row_proposals) if index not in skipped_indexes]
    if preview.row_proposals and not applicable_rows:
        issue = _issue("no_apply_rows", "Every proposed row was skipped")
        return (ApplyResult(False, "No rows to apply", (issue,)), None)

    unresolved_duplicates = [
        candidate for candidate in preview.duplicate_candidates
        if candidate.proposal_index not in left_out_indexes
        and (not isinstance(candidate.decision, str) or candidate.decision not in {"import", "skip"})
    ]
    if invalid_duplicate_decision or unreviewed_duplicate_rows or unresolved_duplicates:
        issue = _issue("duplicate_review_required", "Every duplicate candidate requires an import or skip decision")
        return (ApplyResult(False, "Duplicate decisions are required", (issue,)), None)

    # Current import previews carry stable transaction IDs. Treat a new append
    # with one as classification-enabled even if a malformed caller omitted
    # its taxonomy fingerprint. Preserve the legacy ID-less append contract.
    malformed_transaction_id = any(
        proposal.destination_row == 0
        and "Transaction ID" in proposal.after
        and proposal.after.get("Transaction ID") is not None
        and proposal.after.get("Transaction ID") != ""
        and (
            not isinstance(proposal.after.get("Transaction ID"), str)
            or proposal.after.get("Transaction ID") != proposal.after.get("Transaction ID").strip()
            or not proposal.after.get("Transaction ID").strip()
        )
        for proposal in applicable_rows
    )
    if malformed_transaction_id:
        issue = _issue("malformed_transaction_id", "An appended transaction ID must be a non-empty, trimmed string")
        return (ApplyResult(False, "Import preview is invalid", (issue,)), None)

    has_identified_import_rows = any(
        proposal.destination_row == 0
        and isinstance(proposal.after.get("Transaction ID"), str)
        and bool(proposal.after.get("Transaction ID", "").strip())
        for proposal in applicable_rows
    )
    classification_enabled = bool(applicable_rows) and (
        has_identified_import_rows
        or bool(preview.taxonomy_fingerprint)
        or any(proposal.classification is not None for proposal in applicable_rows)
    )
    if classification_enabled and not preview.taxonomy_fingerprint:
        issue = _issue("stale_taxonomy_fingerprint", "Classification preview has no taxonomy fingerprint")
        return (ApplyResult(False, "Classification preview is invalid", (issue,)), None)

    if preview.taxonomy_fingerprint or classification_enabled:
        snapshot = read_snapshot(workbook_path)
        current_taxonomy = taxonomy_fingerprint(snapshot.taxonomy_nodes, snapshot.merchant_aliases)
        if preview.taxonomy_fingerprint and current_taxonomy != preview.taxonomy_fingerprint:
            issue = _issue("stale_taxonomy_fingerprint", "Taxonomy changed after preview")
            return (ApplyResult(False, "Stale taxonomy preview", (issue,)), None)

    # Staged drafts are written whenever present, so validate them even without classification.
    staged = preview.taxonomy_additions or TaxonomyAdditions()
    if staged.nodes or staged.merchants:
        if snapshot is None:
            snapshot = read_snapshot(workbook_path)
        addition_issues = validate_additions(staged, snapshot)
        if addition_issues:
            return (ApplyResult(False, "New entries are invalid", addition_issues), None)

    new_labels: tuple[TransactionLabel, ...] = ()
    aliases_to_write: tuple[MerchantAlias, ...] = ()
    expected_aliases: tuple[MerchantAlias, ...] = ()
    if classification_enabled:
        if snapshot is None:
            issue = _issue("classification_validation_failed", "Current classification registries are unavailable")
            return (ApplyResult(False, "Classification review is invalid", (issue,)), None)
        registry_errors = [issue for issue in snapshot.issues if issue.severity == "error"]
        if registry_errors:
            return (ApplyResult(False, "Workbook classification registry is invalid", tuple(registry_errors)), None)
        additions = staged
        classification_issues, new_labels, aliases_to_write, expected_aliases = _prepare_import_metadata(
            applicable_rows,
            snapshot,
            additions,
        )
        if classification_issues:
            result_issues = list(classification_issues)
            if not any(issue.code == "purpose_review_required" for issue in result_issues):
                result_issues.insert(0, _issue(
                    "purpose_review_required",
                    "Every non-skipped import row requires a valid owner-approved classification including Purpose",
                ))
            return (ApplyResult(False, "Classification review is invalid", tuple(result_issues)), None)

    if not preview.row_proposals:
        return (ApplyResult(False, "No changes to apply", (
            _issue("no_changes", "The preview contains no ledger changes"),
        )), None)

    blocking_codes = {
        "missing_workbook", "unreadable_workbook", "unknown_ledger_schema",
        "unsupported_feature", "no_changes", "missing_month_sheet",
        "category_review_required", "invalid_category", "readonly_field_edit",
        "formula_managed_edit", "source_row_not_found", "duplicate_review_required",
        "malformed_transaction", "statement_header_missing", "missing_amount",
        "password_required", "incorrect_password", "malformed_pdf", "unsupported_file",
    }
    duplicate_review_complete = bool(preview.duplicate_candidates) and not invalid_duplicate_decision and not unresolved_duplicates
    blocking = [
        issue for issue in preview.issues
        if (issue.code in blocking_codes or issue.severity == "error")
        and not (issue.code == "duplicate_review_required" and duplicate_review_complete)
    ]
    if blocking:
        return (ApplyResult(False, "Preview is blocked by unresolved issues", tuple(blocking)), None)

    if not workbook_path.exists():
        issue = _issue("missing_workbook", f"Workbook not found: {workbook_path}")
        return (ApplyResult(False, "Workbook is missing", (issue,)), None)

    if workbook_fingerprint(workbook_path) != preview.source_fingerprint:
        issue = _issue("stale_fingerprint", "Workbook changed after preview")
        return (ApplyResult(False, "Stale workbook preview", (issue,)), None)

    if is_workbook_locked(workbook_path):
        issue = _issue("workbook_locked", WORKBOOK_LOCKED_MESSAGE)
        return (ApplyResult(False, "Workbook is locked", (issue,)), None)

    if workbook_path.suffix.lower() == ".xlsm":
        issue = _issue("unsupported_feature", "Macro-enabled workbooks are not supported")
        return (ApplyResult(False, "Unsupported workbook feature", (issue,)), None)

    header_rows = inspect_schema(workbook_path).header_rows
    return None, _ApplyPlan(
        applicable_rows=tuple(applicable_rows),
        new_labels=new_labels,
        aliases_to_write=aliases_to_write,
        expected_aliases=expected_aliases,
        header_rows=header_rows,
    )


def _same_amount(left: float | None, right: float | None) -> bool:
    if left is None or right is None:
        return left is None and right is None
    return abs(left - right) < 0.005


_LEDGER_COLUMNS = ("Month", "Date", "Description", "Category", "Income", "Expenses", "Balance", "Transaction ID")


def _write_row_values(sheet, target_row: int, after: Mapping[str, object]) -> None:
    """Write the named ledger cells of one row and restore its Balance formula."""
    for column, name in enumerate(_LEDGER_COLUMNS, start=1):
        if name in after:
            value = after[name]
            cell = sheet.cell(target_row, column)
            if not isinstance(cell, MergedCell) and (value is None or isinstance(value, (bool, int, float, str, date, datetime))):
                cell.value = value
    balance_cell = sheet.cell(target_row, 7)
    if not isinstance(balance_cell, MergedCell):
        balance_cell.value = f"=SUM($E$4:E{target_row})-SUM($F$4:F{target_row})"


def _row_used(sheet, row: int, last_column: int) -> bool:
    # Column 7 (Balance) holds a formula on every template row and is rewritten on write, so it never marks a row as used.
    return any(sheet.cell(row, column).value is not None for column in range(1, last_column + 1) if column != 7)


def sort_ledger_rows(sheet, header_row: int) -> bool:
    """Re-pack a month sheet's rows from just under the header, oldest date first.

    Values move with their row; Balance is rewritten. A row without a stored
    Transaction ID (column 8) could lose its labels if moved, so such a sheet is left as it is.
    """
    last_column = max(sheet.max_column, 9)
    used = [row for row in range(header_row + 1, sheet.max_row + 1) if _row_used(sheet, row, last_column)]
    if any(sheet.cell(row, 8).value in (None, "") for row in used):
        return False
    columns = [column for column in range(1, last_column + 1) if column != 7]
    records = [[sheet.cell(row, column).value for column in columns] for row in used]
    def when(i: int):
        value = records[i][1]
        return (parse_ledger_date(value) or date.max, value.time() if isinstance(value, datetime) else time.min, i)

    order = sorted(range(len(records)), key=when)
    for row in used:
        for column in columns:
            sheet.cell(row, column).value = None
    for offset, index in enumerate(order):
        row = header_row + 1 + offset
        for column, value in zip(columns, records[index]):
            sheet.cell(row, column).value = value
        sheet.cell(row, 7).value = f"=SUM($E$4:E{row})-SUM($F$4:F{row})"
    return True


def _write_temporary_workbook(workbook_path: Path, preview: ChangePreview, plan: _ApplyPlan, temp_path: Path) -> None:
    """Write approved rows, labels, aliases and the summary into temp_path. The workbook is not replaced here."""
    applicable_rows = plan.applicable_rows
    new_labels = plan.new_labels
    aliases_to_write = plan.aliases_to_write
    header_rows = plan.header_rows
    workbook = load_workbook(workbook_path, data_only=False)
    try:
        write_additions(workbook, preview.taxonomy_additions or TaxonomyAdditions())
        for proposal in applicable_rows:
            sheet = workbook[proposal.destination_sheet]
            if proposal.destination_row:
                target_row = proposal.destination_row
            else:
                header_row = header_rows[proposal.destination_sheet]
                target_row = header_row + 1
                for candidate_row in range(header_row + 1, sheet.max_row + 1):
                    if not _row_used(sheet, candidate_row, 9):
                        target_row = candidate_row
                        break
                else:
                    target_row = sheet.max_row + 1

            _write_row_values(sheet, target_row, proposal.after)
            receipt_column = next((cell.column for cell in sheet[header_rows[proposal.destination_sheet]]
                                   if str(cell.value or "").strip().casefold() in ("receipt no", "receipt_no")), None)
            if receipt_column and proposal.after.get("Receipt No"):
                sheet.cell(target_row, receipt_column).value = str(proposal.after["Receipt No"])

            if proposal.destination_row == 0 and not proposal.after.get("Transaction ID"):
                sheet.cell(target_row, 8).value = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{preview.source_fingerprint}|{target_row}|{proposal.after.get('Description', '')}"))

            if not proposal.destination_row:
                for table in sheet.tables.values():
                    ref = table.ref
                    if ":" in ref:
                        start, end = ref.split(":", 1)
                        end_row = int("".join(filter(str.isdigit, end)))
                        if target_row > end_row:
                            table.ref = f"{start}:{end[0]}{target_row}" if end[0].isalpha() else f"{start}:G{target_row}"

        # Appended rows land in the first empty row; re-sort so each month reads in date order.
        for sheet_name in {p.destination_sheet for p in applicable_rows if not p.destination_row}:
            sort_ledger_rows(workbook[sheet_name], header_rows[sheet_name])

        label_rows = tuple(
            {
                "Transaction ID": label.transaction_id,
                "Dimension": label.dimension,
                "Label ID": label.label_id,
                "Assignment Method": label.assignment_method,
                "Review Status": label.review_status,
            }
            for label in new_labels
        )
        alias_rows = tuple(
            {
                "Alias ID": alias.alias_id,
                "Merchant ID": alias.merchant_id,
                "Normalized Pattern": alias.normalized_pattern,
                "Match Type": alias.match_type,
                "Active": alias.active,
            }
            for alias in aliases_to_write
        )
        append_table_rows(
            workbook,
            "Transaction Labels",
            "TransactionLabelsTable",
            ("Transaction ID", "Dimension", "Label ID", "Assignment Method", "Review Status"),
            label_rows,
        )
        append_table_rows(
            workbook,
            "Merchant Aliases",
            "MerchantAliasesTable",
            ("Alias ID", "Merchant ID", "Normalized Pattern", "Match Type", "Active"),
            alias_rows,
        )

        workbook.save(temp_path)
    finally:
        workbook.close()



def apply_preview(workbook_path: Path, preview: ChangePreview, *, confirmed: bool) -> ApplyResult:
    """The only workbook-writing entry point for CLI and R workflows."""
    workbook_path = Path(workbook_path)

    if not confirmed:
        return ApplyResult(False, "Preview requires explicit confirmation", (
            _issue("confirmation_required", "The user must confirm the preview before apply"),
        ))

    blocked, plan = _validate_apply_request(workbook_path, preview)
    if blocked is not None:
        return blocked
    assert plan is not None

    def verify(post_schema) -> list[ValidationIssue]:
        issues: list[ValidationIssue] = []
        written_label_set = set(post_schema.transaction_labels)
        if any(label not in written_label_set for label in plan.new_labels):
            issues.append(_issue(
                "label_round_trip_failed",
                "Approved classification links did not survive temporary workbook validation",
            ))
        written_alias_set = set(post_schema.merchant_aliases)
        if any(alias not in written_alias_set for alias in plan.expected_aliases):
            issues.append(_issue(
                "alias_round_trip_failed",
                "Approved merchant aliases did not survive temporary workbook validation",
            ))
        issues.extend(additions_round_trip_issues(preview.taxonomy_additions or TaxonomyAdditions(), post_schema))
        return issues

    return guarded_workbook_write(
        workbook_path,
        preview.source_fingerprint,
        write=lambda source, temp: _write_temporary_workbook(source, preview, plan, temp),
        verify=verify,
        audit={
            "source_basename": source_pdf_name(preview),
            "row_count": len(plan.applicable_rows),
            "duplicate_count": len(preview.duplicate_candidates),
        },
    )


def source_pdf_name(preview: ChangePreview) -> str:
    """Return a privacy-safe placeholder for audit metadata."""
    return "selected-pdf"
