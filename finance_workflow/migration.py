"""Read-only migration preview and separate-candidate legacy workbook migration."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Mapping, Sequence

from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter

from .models import (
    MigrationDecision,
    MigrationGroup,
    MigrationPreview,
    MigrationResult,
    ValidationIssue,
)
from .labels import validate_import_assignment
from .taxonomy import (
    ClassificationAssignment,
    Merchant,
    MerchantAlias,
    TaxonomyNode,
    validate_purpose_assignment,
    validate_taxonomy,
)
from .schema import inspect_schema
from .workbook import read_snapshot, workbook_fingerprint


_TRANSACTION_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")


def _normalize_key(description: str) -> str:
    normalized = re.sub(r"[\W_]+", "_", description.casefold()).strip("_")
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:8]
    return f"{normalized or 'blank'}_{digest}"


def stable_migration_transaction_id(source_fingerprint: str, source_sheet: str, source_row: int) -> str:
    """Derive a transaction ID from the source file's exact bytes and its sheet/row coordinates.

    Any edit to the source changes every generated ID, so decisions made against an
    earlier preview fail closed instead of being applied to the wrong rows.
    """
    if not isinstance(source_fingerprint, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", source_fingerprint):
        raise ValueError("Source fingerprint must be a SHA-256 hex digest")
    if not isinstance(source_sheet, str) or not source_sheet.strip():
        raise ValueError("Source sheet is required")
    if isinstance(source_row, bool) or not isinstance(source_row, int) or source_row < 1:
        raise ValueError("Source row must be a positive integer")
    name = f"mpesa-import:migration:v1:{source_fingerprint.lower()}:{source_sheet}:{source_row}"
    return str(uuid.uuid5(uuid.NAMESPACE_URL, name))


def _raw_migration_transaction_ids(source_path: Path, snapshot) -> dict[tuple[str, int], object | None]:
    schema = inspect_schema(source_path)
    workbook = load_workbook(source_path, data_only=False, read_only=True)
    raw_ids: dict[tuple[str, int], object | None] = {}
    try:
        for sheet_name in schema.month_sheets:
            sheet = workbook[sheet_name]
            header_row = schema.header_rows[sheet_name]
            id_column = next((
                cell.column for cell in sheet[header_row]
                if str(cell.value or "").strip().casefold() in {"transaction id", "transaction_id"}
            ), None)
            for transaction in snapshot.transactions:
                if transaction.source_sheet == sheet_name:
                    raw_ids[(transaction.source_sheet, transaction.source_row)] = (
                        sheet.cell(transaction.source_row, id_column).value if id_column is not None else None
                    )
    finally:
        workbook.close()
    return raw_ids


def _migration_transaction_ids(snapshot, source_path: Path) -> tuple[dict[tuple[str, int], str], tuple[ValidationIssue, ...]]:
    ids_by_row: dict[tuple[str, int], str] = {}
    seen: dict[str, tuple[str, int]] = {}
    issues: list[ValidationIssue] = []
    raw_ids = _raw_migration_transaction_ids(source_path, snapshot)
    for transaction in snapshot.transactions:
        coordinate = (transaction.source_sheet, transaction.source_row)
        existing_id = raw_ids.get(coordinate)
        if existing_id is None or (isinstance(existing_id, str) and not existing_id.strip()):
            transaction_id = stable_migration_transaction_id(
                snapshot.fingerprint_sha256, transaction.source_sheet, transaction.source_row,
            )
        elif (
            not isinstance(existing_id, str)
            or existing_id != existing_id.strip()
            or not _TRANSACTION_ID_RE.fullmatch(existing_id)
        ):
            issues.append(_issue(
                "malformed_transaction_id",
                "Legacy workbook contains a malformed transaction ID",
                sheet=transaction.source_sheet,
                coordinate=f"{transaction.source_sheet}!{transaction.source_row}",
            ))
            continue
        else:
            transaction_id = existing_id

        earlier = seen.get(transaction_id)
        if earlier is not None:
            issues.append(_issue(
                "duplicate_transaction_id",
                "Legacy workbook contains duplicate transaction IDs",
                sheet=transaction.source_sheet,
                coordinate=f"{transaction.source_sheet}!{transaction.source_row}",
            ))
            continue
        seen[transaction_id] = coordinate
        ids_by_row[coordinate] = transaction_id
    return ids_by_row, tuple(issues)


def preview_migration(source_path: Path) -> MigrationPreview:
    source_path = Path(source_path)
    snapshot = read_snapshot(source_path)
    ids_by_row, id_issues = _migration_transaction_ids(snapshot, source_path)
    grouped: dict[str, dict[str, object]] = {}

    for transaction in snapshot.transactions:
        key = _normalize_key(transaction.description)
        group = grouped.setdefault(key, {"ids": [], "labels": {}})
        transaction_ids = group["ids"]
        assert isinstance(transaction_ids, list)
        transaction_ids.append(ids_by_row.get(
            (transaction.source_sheet, transaction.source_row),
            stable_migration_transaction_id(snapshot.fingerprint_sha256, transaction.source_sheet, transaction.source_row),
        ))
        labels = group["labels"]
        assert isinstance(labels, dict)
        label = transaction.category or "Uncategorized"
        labels[label] = int(labels.get(label, 0)) + 1

    groups: list[MigrationGroup] = []
    for key in sorted(grouped):
        group = grouped[key]
        ids = tuple(group["ids"])
        labels = dict(group["labels"])
        groups.append(MigrationGroup(key, ids, labels, len(labels) > 1))

    source_row_count = len(snapshot.transactions)
    income_total = sum(float(row.income or 0.0) for row in snapshot.transactions)
    expense_total = sum(float(row.expenses or 0.0) for row in snapshot.transactions)
    return MigrationPreview(
        source_fingerprint=snapshot.fingerprint_sha256,
        groups=tuple(groups),
        source_row_count=source_row_count,
        income_total=income_total,
        expense_total=expense_total,
        issues=(*snapshot.issues, *id_issues),
    )


def _issue(
    code: str,
    message: str,
    *,
    sheet: str | None = None,
    coordinate: str | None = None,
) -> ValidationIssue:
    return ValidationIssue(code=code, message=message, sheet=sheet, coordinate=coordinate)


def _json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    parsed: dict[str, object] = {}
    for key, value in pairs:
        if key in parsed:
            raise ValueError("Duplicate JSON field")
        parsed[key] = value
    return parsed


def _read_json_object(path: Path, kind: str) -> dict[str, object]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_json_object)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, RecursionError):
        raise ValueError(f"{kind} JSON is unreadable or malformed") from None
    if not isinstance(data, dict):
        raise ValueError(f"{kind} JSON must be an object")
    return data


def _strict_record(
    value: object,
    *,
    allowed: set[str],
    required: set[str],
    kind: str,
) -> dict[str, object]:
    if not isinstance(value, dict) or set(value) - allowed or required - set(value):
        raise ValueError(f"{kind} record has invalid fields")
    return value


def _required_string(record: Mapping[str, object], key: str, kind: str) -> str:
    value = record.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{kind} field is invalid")
    return value


def _optional_string(record: Mapping[str, object], key: str, kind: str) -> str | None:
    value = record.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{kind} field is invalid")
    return value


def load_migration_taxonomy_json(
    path: Path,
) -> tuple[tuple[TaxonomyNode, ...], tuple[Merchant, ...], tuple[MerchantAlias, ...]]:
    """Load the explicit, owner-authored taxonomy contract without echoing its values."""
    raw = _read_json_object(path, "Taxonomy")
    if set(raw) != {"nodes", "merchants", "aliases"}:
        raise ValueError("Taxonomy JSON must contain nodes, merchants, and aliases arrays")
    if not all(isinstance(raw[key], list) for key in ("nodes", "merchants", "aliases")):
        raise ValueError("Taxonomy JSON must contain nodes, merchants, and aliases arrays")

    nodes: list[TaxonomyNode] = []
    for item in raw["nodes"]:
        record = _strict_record(
            item,
            allowed={"label_id", "dimension", "display_name", "parent_id", "active"},
            required={"label_id", "dimension", "display_name", "parent_id", "active"},
            kind="Taxonomy",
        )
        label_id = _required_string(record, "label_id", "Taxonomy")
        dimension = _required_string(record, "dimension", "Taxonomy")
        display_name = _required_string(record, "display_name", "Taxonomy")
        parent_id = _optional_string(record, "parent_id", "Taxonomy")
        active = record.get("active")
        if dimension not in {"purpose", "tag", "flow"} or type(active) is not bool:
            raise ValueError("Taxonomy record has invalid fields")
        nodes.append(TaxonomyNode(label_id, dimension, display_name, parent_id, active))

    merchants: list[Merchant] = []
    for item in raw["merchants"]:
        record = _strict_record(
            item,
            allowed={"merchant_id", "display_name", "active"},
            required={"merchant_id", "display_name", "active"},
            kind="Merchant",
        )
        merchant_id = _required_string(record, "merchant_id", "Merchant")
        display_name = _required_string(record, "display_name", "Merchant")
        active = record.get("active")
        if type(active) is not bool:
            raise ValueError("Merchant record has invalid fields")
        merchants.append(Merchant(merchant_id, display_name, active))

    aliases: list[MerchantAlias] = []
    for item in raw["aliases"]:
        record = _strict_record(
            item,
            allowed={"alias_id", "merchant_id", "normalized_pattern", "match_type", "active"},
            required={"alias_id", "merchant_id", "normalized_pattern", "match_type", "active"},
            kind="Merchant alias",
        )
        alias_id = _required_string(record, "alias_id", "Merchant alias")
        merchant_id = _required_string(record, "merchant_id", "Merchant alias")
        pattern = _required_string(record, "normalized_pattern", "Merchant alias")
        match_type = _required_string(record, "match_type", "Merchant alias")
        active = record.get("active")
        if match_type not in {"exact", "prefix"} or type(active) is not bool:
            raise ValueError("Merchant alias record has invalid fields")
        aliases.append(MerchantAlias(alias_id, merchant_id, pattern, match_type, active))

    taxonomy_issues = validate_taxonomy(nodes)
    if taxonomy_issues:
        raise ValueError("Taxonomy JSON contains invalid taxonomy references")
    merchant_ids = {merchant.merchant_id for merchant in merchants}
    if len(merchant_ids) != len(merchants) or any(not merchant.merchant_id.strip() for merchant in merchants):
        raise ValueError("Taxonomy JSON contains invalid merchant references")
    alias_ids: set[str] = set()
    for alias in aliases:
        if (
            alias.alias_id in alias_ids
            or alias.merchant_id not in merchant_ids
            or not alias.normalized_pattern.strip()
        ):
            raise ValueError("Taxonomy JSON contains invalid merchant references")
        alias_ids.add(alias.alias_id)
    return tuple(nodes), tuple(merchants), tuple(aliases)


def load_migration_decisions_json(path: Path) -> tuple[MigrationDecision, ...]:
    """Load owner decisions from the documented typed, local JSON format."""
    raw = _read_json_object(path, "Decision")
    if set(raw) != {"decisions"} or not isinstance(raw.get("decisions"), list):
        raise ValueError("Decision JSON must contain a decisions array")
    decisions: list[MigrationDecision] = []
    for item in raw["decisions"]:
        record = _strict_record(
            item,
            allowed={
                "transaction_id", "flow_id", "purpose_leaf_id", "tag_ids",
                "merchant_id", "merchant_alias_id", "owner_approved",
            },
            required={"transaction_id", "tag_ids", "owner_approved"},
            kind="Decision",
        )
        transaction_id = _required_string(record, "transaction_id", "Decision")
        tags = record.get("tag_ids")
        owner_approved = record.get("owner_approved")
        if not isinstance(tags, list) or any(not isinstance(tag, str) or not tag.strip() for tag in tags):
            raise ValueError("Decision record has invalid fields")
        if len(set(tags)) != len(tags) or type(owner_approved) is not bool:
            raise ValueError("Decision record has invalid fields")
        decisions.append(MigrationDecision(
            transaction_id=transaction_id,
            flow_id=_optional_string(record, "flow_id", "Decision"),
            purpose_leaf_id=_optional_string(record, "purpose_leaf_id", "Decision"),
            tag_ids=tuple(tags),
            merchant_id=_optional_string(record, "merchant_id", "Decision"),
            merchant_alias_id=_optional_string(record, "merchant_alias_id", "Decision"),
            owner_approved=owner_approved,
        ))
    return tuple(decisions)


def _validate_migration_decisions(
    decisions: Sequence[MigrationDecision],
    transaction_ids: set[str],
    taxonomy: Sequence[TaxonomyNode],
    merchants: Sequence[Merchant],
    aliases: Sequence[MerchantAlias],
) -> tuple[ValidationIssue, ...]:
    issues: list[ValidationIssue] = []
    nodes_by_id = {node.label_id: node for node in taxonomy}
    merchants_by_id = {merchant.merchant_id: merchant for merchant in merchants}
    aliases_by_id = {alias.alias_id: alias for alias in aliases}
    seen_transactions: set[str] = set()

    for decision in decisions:
        if not isinstance(decision, MigrationDecision):
            issues.append(_issue("invalid_migration_decision", "Migration decision is invalid"))
            continue
        if not isinstance(decision.transaction_id, str) or not decision.transaction_id.strip():
            issues.append(_issue("invalid_migration_decision", "Migration decision is invalid"))
            continue
        if decision.transaction_id not in transaction_ids:
            issues.append(_issue("unknown_transaction_id", "Migration decision references an unknown transaction ID"))
        elif decision.transaction_id in seen_transactions:
            issues.append(_issue("duplicate_migration_decision", "Migration contains duplicate decisions for a transaction"))
        seen_transactions.add(decision.transaction_id)
        if type(decision.owner_approved) is not bool:
            issues.append(_issue("invalid_review_status", "Migration decision approval must be boolean"))
        optional_ids = (
            decision.flow_id,
            decision.purpose_leaf_id,
            decision.merchant_id,
            decision.merchant_alias_id,
        )
        if any(value is not None and (not isinstance(value, str) or not value.strip()) for value in optional_ids):
            issues.append(_issue("invalid_migration_decision", "Migration decision is invalid"))
            continue
        if decision.merchant_id is not None and decision.merchant_alias_id is None:
            issues.append(_issue(
                "merchant_alias_required",
                "A transaction Merchant selection requires a Merchant Alias to persist safely",
            ))
        if (
            not isinstance(decision.tag_ids, (tuple, list))
            or any(not isinstance(tag_id, str) or not tag_id.strip() for tag_id in decision.tag_ids)
            or len(set(decision.tag_ids)) != len(decision.tag_ids)
        ):
            issues.append(_issue("invalid_tags", "Migration decision tags must be unique IDs"))
            continue
        tag_ids: Sequence[str] = decision.tag_ids
        if type(decision.owner_approved) is not bool:
            continue

        if decision.owner_approved is True:
            assignment = ClassificationAssignment(
                decision.transaction_id,
                decision.flow_id,
                decision.purpose_leaf_id,
                tuple(tag_ids),
                decision.merchant_id,
                "manual",
                None,
                "Owner-authored migration decision",
                "owner-approved",
            )
            issues.extend(validate_import_assignment(assignment, taxonomy, merchants))
        else:
            if decision.purpose_leaf_id is not None:
                issues.extend(validate_purpose_assignment(taxonomy, decision.purpose_leaf_id))
            if decision.flow_id is not None:
                flow = nodes_by_id.get(decision.flow_id)
                if flow is None or not flow.active or flow.dimension != "flow" or flow.parent_id is not None:
                    issues.append(_issue("invalid_flow", "Migration decision contains an invalid Flow ID"))
            for tag_id in tag_ids:
                tag = nodes_by_id.get(tag_id) if isinstance(tag_id, str) else None
                if tag is None or not tag.active or tag.dimension != "tag" or tag.parent_id is not None:
                    issues.append(_issue("invalid_tag", "Migration decision contains an invalid Tag ID"))
            if decision.merchant_id is not None:
                merchant = merchants_by_id.get(decision.merchant_id)
                if merchant is None or not merchant.active:
                    issues.append(_issue("invalid_merchant", "Migration decision contains an invalid Merchant ID"))

        if decision.merchant_alias_id is not None:
            alias = aliases_by_id.get(decision.merchant_alias_id)
            alias_merchant = merchants_by_id.get(alias.merchant_id) if alias is not None else None
            if (
                alias is None
                or (decision.merchant_id is not None and alias.merchant_id != decision.merchant_id)
                or (decision.owner_approved and (not alias.active or alias_merchant is None or not alias_merchant.active))
            ):
                issues.append(_issue("invalid_merchant_alias", "Migration decision contains an invalid Merchant Alias ID"))
    return tuple(issues)


def build_migration_candidate(
    source_path: Path,
    candidate_path: Path,
    *,
    taxonomy: Sequence[TaxonomyNode],
    merchants: Sequence[Merchant],
    aliases: Sequence[MerchantAlias],
    decisions: Sequence[MigrationDecision],
    confirmed: bool,
) -> MigrationResult:
    source_path = Path(source_path)
    candidate_path = Path(candidate_path)

    if source_path.resolve() == candidate_path.resolve():
        return MigrationResult(str(candidate_path), "", "", 0, 0, 0.0, 0.0, (
            _issue("same_source_and_candidate", "Source and candidate paths must differ"),
        ))
    if not source_path.is_file() or not candidate_path.parent.is_dir():
        return MigrationResult(str(candidate_path), "", "", 0, 0, 0.0, 0.0, (
            _issue("missing_path", "Source workbook or candidate folder is missing"),
        ))
    if candidate_path.exists():
        return MigrationResult(str(candidate_path), "", "", 0, 0, 0.0, 0.0, (
            _issue("candidate_exists", "Candidate path already exists"),
        ))
    if confirmed is not True:
        return MigrationResult(str(candidate_path), "", "", 0, 0, 0.0, 0.0, (
            _issue("confirmation_required", "Migration requires explicit confirmation"),
        ))

    source_fingerprint = workbook_fingerprint(source_path)
    preview = preview_migration(source_path)
    source_snapshot = read_snapshot(source_path)
    ids_by_row, id_issues = _migration_transaction_ids(source_snapshot, source_path)
    if id_issues:
        return MigrationResult(
            str(candidate_path), source_fingerprint, "", preview.source_row_count, 0,
            preview.income_total, preview.expense_total, id_issues,
        )

    taxonomy_issues = validate_taxonomy(taxonomy)
    taxonomy_issue_list = [_issue(issue.code, issue.message) for issue in taxonomy_issues]
    merchant_ids = [merchant.merchant_id for merchant in merchants if isinstance(merchant.merchant_id, str)]
    if len(set(merchant_ids)) != len(merchants):
        taxonomy_issue_list.append(_issue("invalid_merchant_registry", "Merchant registry contains invalid or duplicate IDs"))
    merchant_id_set = set(merchant_ids)
    alias_ids: set[str] = set()
    for alias in aliases:
        if (
            not isinstance(alias.alias_id, str)
            or not alias.alias_id.strip()
            or alias.alias_id in alias_ids
            or alias.merchant_id not in merchant_id_set
            or alias.match_type not in {"exact", "prefix"}
            or not isinstance(alias.normalized_pattern, str)
            or not alias.normalized_pattern.strip()
        ):
            taxonomy_issue_list.append(_issue("invalid_merchant_alias", "Merchant alias registry contains invalid references"))
        else:
            alias_ids.add(alias.alias_id)

    known_transaction_ids = set(ids_by_row.values())
    taxonomy_issue_list.extend(_validate_migration_decisions(
        decisions, known_transaction_ids, taxonomy, merchants, aliases,
    ))
    if taxonomy_issue_list:
        return MigrationResult(
            str(candidate_path), source_fingerprint, "", preview.source_row_count, 0,
            preview.income_total, preview.expense_total, tuple(taxonomy_issue_list),
        )

    sibling = tempfile.NamedTemporaryFile(
        prefix=f".{candidate_path.stem}-",
        suffix=".tmp.xlsx",
        dir=candidate_path.parent,
        delete=False,
    )
    temporary_path = Path(sibling.name)
    sibling.close()

    try:
        shutil.copy2(source_path, temporary_path)
        workbook = load_workbook(temporary_path, data_only=False)
        category_columns: list[tuple[object, int, int]] = []
        legacy_categories: list[str] = []

        for sheet in workbook.worksheets:
            if sheet.title not in ("Taxonomy", "Merchants", "Merchant Aliases", "Transaction Labels"):
                header_row = None
                for row in range(1, sheet.max_row + 1):
                    values = tuple(str(sheet.cell(row, column).value or "").strip().lower() for column in range(1, 9))
                    if "description" in values and "category" in values:
                        header_row = row
                        break
                if header_row is not None:
                    category_column = next(column for column in range(1, sheet.max_column + 1) if str(sheet.cell(header_row, column).value or "").strip().casefold() == "category")
                    category_columns.append((sheet, header_row, category_column))
                    for row in range(header_row + 1, sheet.max_row + 1):
                        category = sheet.cell(row, category_column).value
                        if category is not None and str(category).strip() and str(category).strip() not in legacy_categories:
                            legacy_categories.append(str(category).strip())
                    transaction_id_column = next((
                        column for column in range(1, sheet.max_column + 1)
                        if str(sheet.cell(header_row, column).value or "").strip().casefold() in {"transaction id", "transaction_id"}
                    ), None)
                    if transaction_id_column is None:
                        # The guarded writer reads and writes the Transaction ID in column H.
                        transaction_id_column = 8
                        if sheet.cell(header_row, 8).value not in (None, "") or any(
                            sheet.cell(row, 8).value is not None for row in range(header_row + 1, sheet.max_row + 1)
                        ):
                            workbook.close()
                            temporary_path.unlink(missing_ok=True)
                            return MigrationResult(str(candidate_path), source_fingerprint, "", preview.source_row_count, 0, preview.income_total, preview.expense_total, (
                                _issue("transaction_id_column_conflict", "Cannot safely add the Transaction ID column"),
                            ))
                        sheet.cell(header_row, transaction_id_column, "Transaction ID")
                    # The legacy column goes after every used header, so existing data
                    # (for example a Notes column in I) is never overwritten.
                    used_columns = [
                        column for column in range(1, sheet.max_column + 1)
                        if sheet.cell(header_row, column).value not in (None, "")
                    ] + [transaction_id_column]
                    legacy_column = max(used_columns) + 1
                    if any(sheet.cell(row, legacy_column).value is not None for row in range(header_row + 1, sheet.max_row + 1)):
                        workbook.close()
                        temporary_path.unlink(missing_ok=True)
                        return MigrationResult(str(candidate_path), source_fingerprint, "", preview.source_row_count, 0, preview.income_total, preview.expense_total, (
                            _issue("legacy_column_conflict", "Cannot safely add the Legacy Category column"),
                        ))
                    sheet.cell(header_row, legacy_column, "Legacy Category")
                    for row in range(header_row + 1, sheet.max_row + 1):
                        transaction_id = ids_by_row.get((sheet.title, row))
                        if transaction_id is not None:
                            sheet.cell(row, transaction_id_column, transaction_id)
                        if sheet.cell(row, category_column).value is not None:
                            sheet.cell(row, legacy_column, sheet.cell(row, category_column).value)
                    last_column = get_column_letter(max(legacy_column, transaction_id_column))
                    header_row_range = f"A{header_row}:{last_column}{sheet.max_row}"
                    table_name = f"Legacy_Audit_{re.sub(r'[^A-Za-z0-9_]', '_', sheet.title)}"[:200]
                    if table_name not in sheet.tables:
                        table = Table(displayName=table_name, ref=header_row_range)
                        table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
                        sheet.add_table(table)

        # Older ledgers frequently have a Categories sheet but no Excel list
        # validation (or no Categories sheet at all). Preserve every existing
        # value and make those values the explicit workbook vocabulary so the
        # migrated candidate can pass normal snapshot validation and accept
        # future blank-category imports whose Purpose is reviewed separately.
        if "Categories" in workbook.sheetnames:
            categories_sheet = workbook["Categories"]
        else:
            categories_sheet = workbook.create_sheet("Categories")
            categories_sheet.sheet_state = "hidden"
        category_values: list[str] = []
        for row in range(1, categories_sheet.max_row + 1):
            value = categories_sheet.cell(row, 1).value
            if isinstance(value, str) and value.strip() and value.strip() not in category_values:
                category_values.append(value.strip())
        for category in legacy_categories:
            if category not in category_values:
                category_values.append(category)
        for row, category in enumerate(category_values, start=1):
            categories_sheet.cell(row, 1, category)
        if category_values:
            formula = f"Categories!$A$1:$A${len(category_values)}"
            for sheet, header_row, category_column in category_columns:
                letter = get_column_letter(category_column)
                target = f"{letter}{header_row + 1}:{letter}{max(1000, sheet.max_row)}"
                matching = []
                for validation in sheet.data_validations.dataValidation:
                    if any(area.min_col <= category_column <= area.max_col for area in validation.sqref.ranges):
                        matching.append(validation)
                if matching:
                    for validation in matching:
                        validation.type = "list"
                        validation.formula1 = formula
                        validation.allow_blank = True
                        validation.sqref = target
                else:
                    validation = DataValidation(type="list", formula1=formula, allow_blank=True)
                    validation.error = "Choose a category from the workbook list"
                    validation.showErrorMessage = True
                    validation.errorTitle = "Invalid category"
                    validation.prompt = "Select a category"
                    validation.promptTitle = "Category"
                    sheet.add_data_validation(validation)
                    validation.add(target)

        def replace_or_create(sheet_name: str, headers: tuple[str, ...]):
            if sheet_name in workbook.sheetnames:
                sheet = workbook[sheet_name]
                if sheet.max_row:
                    sheet.delete_rows(1, sheet.max_row)
            else:
                sheet = workbook.create_sheet(sheet_name)
            for column, header in enumerate(headers, start=1):
                cell = sheet.cell(1, column, header)
                cell.font = Font(bold=True)
                cell.fill = PatternFill(fill_type="solid", fgColor="D9EAD3")
            return sheet

        taxonomy_sheet = replace_or_create("Taxonomy", ("Label ID", "Dimension", "Display Name", "Parent ID", "Active"))
        for row, node in enumerate(taxonomy, start=2):
            taxonomy_sheet.append([node.label_id, node.dimension, node.display_name, node.parent_id, node.active])

        merchant_sheet = replace_or_create("Merchants", ("Merchant ID", "Display Name", "Active"))
        for row, merchant in enumerate(merchants, start=2):
            merchant_sheet.append([merchant.merchant_id, merchant.display_name, merchant.active])

        alias_sheet = replace_or_create("Merchant Aliases", ("Alias ID", "Merchant ID", "Normalized Pattern", "Match Type", "Active"))
        for alias in aliases:
            alias_sheet.append([alias.alias_id, alias.merchant_id, alias.normalized_pattern, alias.match_type, alias.active])

        label_sheet = replace_or_create("Transaction Labels", ("Transaction ID", "Dimension", "Label ID", "Assignment Method", "Review Status"))
        for label in source_snapshot.transaction_labels:
            label_sheet.append([label.transaction_id, label.dimension, label.label_id, label.assignment_method, label.review_status])
        for decision in decisions:
            review_status = "owner-approved" if decision.owner_approved else "pending"
            if decision.purpose_leaf_id:
                label_sheet.append([decision.transaction_id, "purpose", decision.purpose_leaf_id, "manual", review_status])
            if decision.flow_id:
                label_sheet.append([decision.transaction_id, "flow", decision.flow_id, "manual", review_status])
            for tag_id in decision.tag_ids:
                label_sheet.append([decision.transaction_id, "tag", tag_id, "manual", review_status])

        # Migration output becomes the live workbook for subsequent guarded
        # imports. Ensure the append-only classification registries have real
        # Excel tables even when the source legacy workbook had plain sheets
        # or no label/alias records at all.
        registry_tables = (
            ("Taxonomy", "TaxonomyTable", 5),
            ("Merchants", "MerchantsTable", 3),
            ("Merchant Aliases", "MerchantAliasesTable", 5),
            ("Transaction Labels", "TransactionLabelsTable", 5),
        )
        for sheet_name, table_name, column_count in registry_tables:
            sheet = workbook[sheet_name]
            for existing_name in list(sheet.tables):
                del sheet.tables[existing_name]
            last_column = chr(ord("A") + column_count - 1)
            table = Table(displayName=table_name, ref=f"A1:{last_column}{max(1, sheet.max_row)}")
            table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
            sheet.add_table(table)

        workbook.save(temporary_path)
        workbook.close()

        candidate_snapshot = read_snapshot(temporary_path)
        candidate_row_count = len(candidate_snapshot.transactions)
        candidate_income = sum(float(row.income or 0.0) for row in candidate_snapshot.transactions)
        candidate_expense = sum(float(row.expenses or 0.0) for row in candidate_snapshot.transactions)
        issues = list(candidate_snapshot.issues)

        for transaction in candidate_snapshot.transactions:
            expected_id = ids_by_row.get((transaction.source_sheet, transaction.source_row))
            if expected_id is None or transaction.transaction_id != expected_id:
                issues.append(_issue(
                    "transaction_id_round_trip_mismatch",
                    "Candidate Transaction IDs differ from the migration preview",
                    sheet=transaction.source_sheet,
                    coordinate=f"{transaction.source_sheet}!{transaction.source_row}",
                ))

        if candidate_row_count != preview.source_row_count:
            issues.append(_issue("row_count_mismatch", "Candidate transaction count differs from source"))
        if abs(candidate_income - preview.income_total) > 0.005:
            issues.append(_issue("income_total_mismatch", "Candidate income total differs from source"))
        if abs(candidate_expense - preview.expense_total) > 0.005:
            issues.append(_issue("expense_total_mismatch", "Candidate expense total differs from source"))

        if issues:
            temporary_path.unlink(missing_ok=True)
            return MigrationResult(str(candidate_path), source_fingerprint, "", preview.source_row_count, candidate_row_count, candidate_income, candidate_expense, tuple(issues))

        if workbook_fingerprint(source_path) != source_fingerprint:
            temporary_path.unlink(missing_ok=True)
            return MigrationResult(str(candidate_path), source_fingerprint, "", preview.source_row_count, candidate_row_count, candidate_income, candidate_expense, (
                _issue("stale_source_fingerprint", "Source workbook changed during migration"),
            ))

        # Publish without overwriting: a hard link fails if the candidate appeared since
        # the exists() check above, so an owner's file is never replaced.
        with open(temporary_path, "rb+") as handle:
            os.fsync(handle.fileno())
        try:
            os.link(temporary_path, candidate_path)
        except FileExistsError:
            temporary_path.unlink(missing_ok=True)
            return MigrationResult(str(candidate_path), source_fingerprint, "", preview.source_row_count, candidate_row_count, candidate_income, candidate_expense, (
                _issue("candidate_exists", "Candidate path appeared during migration; nothing was written"),
            ))
        except OSError:
            # Hard links are unavailable on this filesystem; re-check, then replace.
            if candidate_path.exists():
                temporary_path.unlink(missing_ok=True)
                return MigrationResult(str(candidate_path), source_fingerprint, "", preview.source_row_count, candidate_row_count, candidate_income, candidate_expense, (
                    _issue("candidate_exists", "Candidate path appeared during migration; nothing was written"),
                ))
            os.replace(temporary_path, candidate_path)
        candidate_fingerprint = workbook_fingerprint(candidate_path)
        return MigrationResult(
            str(candidate_path), source_fingerprint, candidate_fingerprint,
            preview.source_row_count, candidate_row_count,
            candidate_income, candidate_expense, (),
        )
    finally:
        temporary_path.unlink(missing_ok=True)
