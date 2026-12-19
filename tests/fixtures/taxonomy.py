"""Synthetic taxonomy fixtures for contract tests."""

from finance_workflow.taxonomy import MerchantAlias, TaxonomyNode


SYNTHETIC_TAXONOMY = (
    TaxonomyNode("purpose", "purpose", "Purpose", None, True),
    TaxonomyNode("purpose_food", "purpose", "Food", "purpose", True),
    TaxonomyNode("purpose_house", "purpose", "Household", "purpose", True),
    TaxonomyNode("purpose_house_rent", "purpose", "Rent", "purpose_house", True),
    TaxonomyNode("tag_essential", "tag", "Essential", None, True),
    TaxonomyNode("tag_recurring", "tag", "Recurring", None, True),
    TaxonomyNode("flow_expense", "flow", "Expense", None, True),
    TaxonomyNode("flow_income", "flow", "Income", None, True),
)

SYNTHETIC_ALIASES = (
    MerchantAlias("alias_market", "merchant_market", "SYNTHETIC MARKET", "exact", True),
)
