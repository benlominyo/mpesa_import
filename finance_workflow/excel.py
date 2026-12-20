"""Excel-backed label validation and summary refresh proposals."""

from __future__ import annotations

from datetime import datetime
from typing import Mapping

from .models import (
    ChangePreview,
    ValidationIssue,
    WorkbookSnapshot,
    WorkbookTableProposal,
)
from .taxonomy import taxonomy_fingerprint
from .workbook import read_snapshot, workbook_fingerprint


def _issue(code: str, message: str, sheet: str = "Transaction Labels", severity: str = "error") -> ValidationIssue:
    return ValidationIssue(code=code, message="Excel classification validation failed.", severity=severity, sheet=sheet)


def validate_excel_classification(snapshot: WorkbookSnapshot) -> tuple[ValidationIssue, ...]:
    """Fail closed for invalid Excel links; pending values never enter training."""
    issues: list[ValidationIssue] = []
    transaction_ids = {row.transaction_id for row in snapshot.transactions if row.transaction_id}
    nodes = {node.label_id: node for node in snapshot.taxonomy_nodes}
    purpose_seen: set[str] = set()
    flow_seen: set[str] = set()

    for label in snapshot.transaction_labels:
        if label.review_status not in ("pending", "owner-approved"):
            issues.append(_issue("invalid_review_status", "Invalid Review Status", "Transaction Labels"))
        elif label.review_status == "pending":
            issues.append(_issue("pending_label", "Pending label is excluded from training", "Transaction Labels", "warning"))

        if label.transaction_id not in transaction_ids:
            issues.append(_issue("unknown_transaction", "Unknown transaction ID", "Transaction Labels"))
        node = nodes.get(label.label_id)
        if node is None:
            issues.append(_issue("unknown_label", "Unknown taxonomy ID", "Transaction Labels"))
            continue
        if not node.active:
            issues.append(_issue("inactive_label", "Inactive taxonomy ID", "Transaction Labels"))
        if node.dimension != label.dimension:
            issues.append(_issue("wrong_dimension", "Label ID dimension mismatch", "Transaction Labels"))

        if label.dimension == "purpose":
            if label.transaction_id in purpose_seen:
                issues.append(_issue("duplicate_purpose", "Multiple Purpose links", "Transaction Labels"))
            purpose_seen.add(label.transaction_id)
            if any(child.parent_id == label.label_id for child in nodes.values() if child.dimension == "purpose"):
                issues.append(_issue("purpose_not_leaf", "Purpose link is not a leaf", "Transaction Labels"))
        elif label.dimension == "flow":
            if label.transaction_id in flow_seen:
                issues.append(_issue("duplicate_flow", "Multiple Flow links", "Transaction Labels"))
            flow_seen.add(label.transaction_id)

    merchant_ids = {merchant.merchant_id for merchant in snapshot.merchants if merchant.active}
    for alias in snapshot.merchant_aliases:
        if not alias.active:
            continue
        if alias.merchant_id not in merchant_ids:
            issues.append(_issue("invalid_merchant_alias", "Alias references unknown or inactive merchant", "Merchant Aliases"))
        if not alias.normalized_pattern:
            issues.append(_issue("invalid_alias_pattern", "Alias pattern is empty", "Merchant Aliases"))

    return tuple(issues)


def preview_summary_refresh(workbook_path) -> ChangePreview:
    """Build an aggregate-only Monthly Analysis update without workbook writes."""
    snapshot = read_snapshot(workbook_path)
    issues = list(snapshot.issues)
    issues.extend(validate_excel_classification(snapshot))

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
            "Purpose Coverage": (
                1.0 - (float(totals["unknown_purpose_expense"]) / float(totals["expenses"])
                       if float(totals["expenses"]) > 0 else 0.0)
            ),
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
