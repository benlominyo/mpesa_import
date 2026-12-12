"""Synthetic owner-approved category rules for tests."""

from finance_workflow.categories import CategoryRule


APPROVED_RULES = (
    CategoryRule(pattern="SUPERMARKET", category="Food", match_type="exact"),
    CategoryRule(pattern="SAFARICOM", category="Utilities", match_type="prefix"),
)

WORKBOOK_CATEGORIES = ("Food", "Utilities", "Transport", "Uncategorized")
