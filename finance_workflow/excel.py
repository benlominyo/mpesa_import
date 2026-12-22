"""Excel-backed classification validation used by the guarded apply check."""

from __future__ import annotations

from .labels import validate_transaction_labels
from .models import ValidationIssue, WorkbookSnapshot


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
