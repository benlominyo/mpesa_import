"""Excel-backed label validation and summary refresh proposals."""

from __future__ import annotations

from datetime import datetime
from typing import Mapping

from .labels import validate_transaction_labels
from .models import (
    ChangePreview,
    ValidationIssue,
    WorkbookSnapshot,
    WorkbookTableProposal,
)
from .taxonomy import taxonomy_fingerprint
from .workbook import read_snapshot, workbook_fingerprint


def _issue(code: str, message: str, sheet: str = "Transaction Labels", severity: str = "error") -> ValidationIssue:
    return ValidationIssue(code=code, message=message, severity=severity, sheet=sheet)


def validate_excel_classification(snapshot: WorkbookSnapshot) -> tuple[ValidationIssue, ...]:
    """Fail closed for invalid Excel links; pending values never enter training."""
    # Label rules live in labels.py only, so Excel and the snapshot agree.
    issues: list[ValidationIssue] = list(validate_transaction_labels(snapshot, snapshot.transaction_labels))
    for label in snapshot.transaction_labels:
        if label.review_status == "pending":
            issues.append(_issue("pending_label", "Pending label is excluded from training", "Transaction Labels", "warning"))

    merchant_ids = {merchant.merchant_id for merchant in snapshot.merchants if merchant.active}
    for alias in snapshot.merchant_aliases:
        if not alias.active:
            continue
        if alias.merchant_id not in merchant_ids:
            issues.append(_issue("invalid_merchant_alias", "Alias references unknown or inactive merchant", "Merchant Aliases"))
        if not alias.normalized_pattern:
            issues.append(_issue("invalid_alias_pattern", "Alias pattern is empty", "Merchant Aliases"))

    return tuple(issues)


def _purpose_coverage(totals: Mapping[str, float | int]) -> float:
    expenses = float(totals["expenses"])
    unknown = float(totals["unknown_purpose_expense"])
    if expenses > 0:
        return 1.0 - unknown / expenses
    # No net spending: coverage is complete only when nothing is unassigned.
    return 1.0 if unknown == 0 else 0.0


def preview_summary_refresh(workbook_path) -> ChangePreview:
    """Build an aggregate-only Monthly Analysis update without workbook writes."""
    snapshot = read_snapshot(workbook_path)
    issues = list(snapshot.issues)
    for issue in validate_excel_classification(snapshot):
        if issue not in issues:  # label issues come from the snapshot too; report each once
            issues.append(issue)

    approved_labels = {
        (label.transaction_id, label.dimension): label.label_id
        for label in snapshot.transaction_labels
        if label.review_status == "owner-approved"
    }

    period_totals: dict[str, dict[str, float | int]] = {}
    for transaction in snapshot.transactions:
        period = transaction.period or "Unknown"
        totals = period_totals.setdefault(period, {
            "income": 0.0, "expenses": 0.0,
            "unknown_purpose_expense": 0.0,
        })
        if transaction.income:
            totals["income"] = float(totals["income"]) + float(transaction.income)
        if transaction.expenses:
            expense = float(transaction.expenses)
            totals["expenses"] = float(totals["expenses"]) + expense
            tx_id = transaction.transaction_id
            if tx_id and not approved_labels.get((tx_id, "purpose")):
                totals["unknown_purpose_expense"] = float(totals["unknown_purpose_expense"]) + expense

    rows: tuple[Mapping[str, object], ...] = tuple(
        {
            "Period": period,
            "Income": float(totals["income"]),
            "Expenses": float(totals["expenses"]),
            "Net": float(totals["income"]) - float(totals["expenses"]),
            "Unknown Purpose Expense": float(totals["unknown_purpose_expense"]),
            "Purpose Coverage": _purpose_coverage(totals),
            "Notes": "Approved labels only",
            "Generated At": datetime.now().isoformat(timespec="seconds"),
            "Taxonomy Version": taxonomy_fingerprint(snapshot.taxonomy_nodes, snapshot.merchant_aliases),
        }
        for period, totals in sorted(period_totals.items())
    )

    table = WorkbookTableProposal(
        sheet_name="Monthly Analysis",
        table_name="MonthlyAnalysisTable",
        rows=rows,
    )
    return ChangePreview(
        source_fingerprint=workbook_fingerprint(workbook_path),
        row_proposals=(),
        duplicate_candidates=(),
        issues=tuple(issues),
        taxonomy_fingerprint=taxonomy_fingerprint(snapshot.taxonomy_nodes, snapshot.merchant_aliases),
        table_proposals=(table,),
    )
