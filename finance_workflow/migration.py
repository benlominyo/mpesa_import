"""Read-only migration preview and separate-candidate legacy workbook migration."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Mapping, Sequence

from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo

from .models import (
    MigrationDecision,
    MigrationGroup,
    MigrationPreview,
    MigrationResult,
    ValidationIssue,
)
from .taxonomy import Merchant, MerchantAlias, TaxonomyNode, validate_taxonomy
from .workbook import read_snapshot, workbook_fingerprint


def _normalize_key(description: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "_", description.casefold()).strip("_")
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:8]
    return f"{normalized or 'blank'}_{digest}"


def preview_migration(source_path: Path) -> MigrationPreview:
    source_path = Path(source_path)
    snapshot = read_snapshot(source_path)
    grouped: dict[str, dict[str, object]] = {}

    for transaction in snapshot.transactions:
        key = _normalize_key(transaction.description)
        group = grouped.setdefault(key, {"ids": [], "labels": {}})
        transaction_ids = group["ids"]
        assert isinstance(transaction_ids, list)
        transaction_ids.append(transaction.transaction_id or f"{transaction.source_sheet}:{transaction.source_row}")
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
        issues=snapshot.issues,
    )


def _issue(code: str, message: str) -> ValidationIssue:
    return ValidationIssue(code=code, message=message)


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
    if candidate_path.exists():
        return MigrationResult(str(candidate_path), "", "", 0, 0, 0.0, 0.0, (
            _issue("candidate_exists", "Candidate path already exists"),
        ))
    if not confirmed:
        return MigrationResult(str(candidate_path), "", "", 0, 0, 0.0, 0.0, (
            _issue("confirmation_required", "Migration requires explicit confirmation"),
        ))

    source_fingerprint = workbook_fingerprint(source_path)
    preview = preview_migration(source_path)
    taxonomy_issues = validate_taxonomy(taxonomy)
    if taxonomy_issues:
        return MigrationResult(str(candidate_path), source_fingerprint, "", preview.source_row_count, 0, preview.income_total, preview.expense_total, tuple(
            _issue(issue.code, issue.message) for issue in taxonomy_issues
        ))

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

        for sheet in workbook.worksheets:
            if sheet.title not in ("Taxonomy", "Merchants", "Merchant Aliases", "Transaction Labels"):
                header_row = None
                for row in range(1, sheet.max_row + 1):
                    values = tuple(str(sheet.cell(row, column).value or "").strip().lower() for column in range(1, 9))
                    if "description" in values and "category" in values:
                        header_row = row
                        break
                if header_row is not None:
                    legacy_column = 9
                    sheet.cell(header_row, legacy_column, "Legacy Category")
                    category_column = next(column for column in range(1, 9) if str(sheet.cell(header_row, column).value or "").strip().casefold() == "category")
                    for row in range(header_row + 1, sheet.max_row + 1):
                        if sheet.cell(row, category_column).value is not None:
                            sheet.cell(row, legacy_column, sheet.cell(row, category_column).value)
                    header_row_range = f"A{header_row}:I{sheet.max_row}"
                    table_name = f"Legacy_Audit_{sheet.title}"[:200]
                    if table_name not in sheet.tables:
                        table = Table(displayName=table_name, ref=header_row_range)
                        table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
                        sheet.add_table(table)

        def replace_or_create(sheet_name: str, headers: tuple[str, ...]):
            if sheet_name in workbook.sheetnames:
                sheet = workbook[sheet_name]
                if sheet.max_row:
                    for row in sheet.iter_rows(min_row=1, max_row=sheet.max_row):
                        for cell in row:
                            cell.value = None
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

        approved_alias_ids = {
            decision.merchant_alias_id
            for decision in decisions
            if decision.owner_approved and decision.merchant_alias_id
        }
        alias_sheet = replace_or_create("Merchant Aliases", ("Alias ID", "Merchant ID", "Normalized Pattern", "Match Type", "Active"))
        for alias in aliases:
            alias_sheet.append([alias.alias_id, alias.merchant_id, alias.normalized_pattern, alias.match_type, alias.alias_id in approved_alias_ids])

        label_sheet = replace_or_create("Transaction Labels", ("Transaction ID", "Dimension", "Label ID", "Assignment Method", "Review Status"))
        for decision in decisions:
            if not decision.owner_approved:
                continue
            if decision.purpose_leaf_id:
                label_sheet.append([decision.transaction_id, "purpose", decision.purpose_leaf_id, "manual", "owner-approved"])
            if decision.flow_id:
                label_sheet.append([decision.transaction_id, "flow", decision.flow_id, "manual", "owner-approved"])
            for tag_id in decision.tag_ids:
                label_sheet.append([decision.transaction_id, "tag", tag_id, "manual", "owner-approved"])

        workbook.save(temporary_path)
        workbook.close()

        candidate_snapshot = read_snapshot(temporary_path)
        candidate_row_count = len(candidate_snapshot.transactions)
        candidate_income = sum(float(row.income or 0.0) for row in candidate_snapshot.transactions)
        candidate_expense = sum(float(row.expenses or 0.0) for row in candidate_snapshot.transactions)
        issues = [
            issue for issue in candidate_snapshot.issues
            if issue.code not in {"category_not_in_validation"}
        ]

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

        os.replace(temporary_path, candidate_path)
        candidate_fingerprint = workbook_fingerprint(candidate_path)
        return MigrationResult(
            str(candidate_path), source_fingerprint, candidate_fingerprint,
            preview.source_row_count, candidate_row_count,
            candidate_income, candidate_expense, (),
        )
    finally:
        temporary_path.unlink(missing_ok=True)
