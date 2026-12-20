"""Synthetic-only analytics fixtures."""

from finance_workflow.models import LedgerTransaction, WorkbookSnapshot
from finance_workflow.taxonomy import TaxonomyNode, TransactionLabel


ANALYTICS_TAXONOMY = (
    TaxonomyNode("purpose_food", "purpose", "Food", None, True),
    TaxonomyNode("purpose_food_grocery", "purpose", "Grocery", "purpose_food", True),
    TaxonomyNode("purpose_rent", "purpose", "Rent", None, True),
    TaxonomyNode("flow_expense", "flow", "Expense", None, True),
    TaxonomyNode("flow_income", "flow", "Income", None, True),
    TaxonomyNode("flow_transfer", "flow", "Transfer", None, True),
)


def synthetic_analytics_snapshot() -> WorkbookSnapshot:
    transactions = (
        LedgerTransaction("2026-01", "2026-01-05", "Synthetic grocery", None, None, 100.0, None, "2026-01", 4, "2026-01", "tx-food"),
        LedgerTransaction("2026-01", "2026-01-06", "Synthetic unknown merchant", None, None, 50.0, None, "2026-01", 5, "2026-01", "tx-unknown"),
        LedgerTransaction("2026-01", "2026-01-07", "Synthetic salary", None, 1000.0, None, None, "2026-01", 6, "2026-01", "tx-income"),
        LedgerTransaction("2026-01", "2026-01-08", "Synthetic transfer", None, None, 200.0, None, "2026-01", 7, "2026-01", "tx-transfer"),
        LedgerTransaction("2026-01", "2026-01-09", "Synthetic refund", None, 25.0, None, None, "2026-01", 8, "2026-01", "tx-refund"),
    )
    labels = (
        TransactionLabel("tx-food", "purpose", "purpose_food_grocery", "manual", "owner-approved"),
        TransactionLabel("tx-food", "flow", "flow_expense", "manual", "owner-approved"),
        TransactionLabel("tx-unknown", "flow", "flow_expense", "manual", "owner-approved"),
        TransactionLabel("tx-income", "flow", "flow_income", "manual", "owner-approved"),
        TransactionLabel("tx-transfer", "flow", "flow_transfer", "manual", "owner-approved"),
    )
    return WorkbookSnapshot(
        path="synthetic.xlsx", fingerprint_sha256="synthetic",
        month_sheets=("2026-01",), transactions=transactions,
        taxonomy_nodes=ANALYTICS_TAXONOMY, transaction_labels=labels,
    )
