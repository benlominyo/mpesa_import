"""Synthetic-only analytics fixtures."""

from finance_workflow.models import LedgerTransaction, WorkbookSnapshot
from finance_workflow.taxonomy import Merchant, MerchantAlias, TaxonomyNode, TransactionLabel


ANALYTICS_TAXONOMY = (
    TaxonomyNode("purpose_food", "purpose", "Food", None, True),
    TaxonomyNode("purpose_food_grocery", "purpose", "Grocery", "purpose_food", True),
    TaxonomyNode("purpose_rent", "purpose", "Rent", None, True),
    TaxonomyNode("flow_expense", "flow", "Expense", None, True),
    TaxonomyNode("flow_income", "flow", "Income", None, True),
    TaxonomyNode("flow_transfer", "flow", "Transfer", None, True),
    TaxonomyNode("flow_refund", "flow", "Refund", None, True),
)

ANALYTICS_FLOW_MAPPING = {
    "expense": "flow_expense",
    "income": "flow_income",
    "transfer": "flow_transfer",
    "refund": "flow_refund",
}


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
        TransactionLabel("tx-refund", "flow", "flow_refund", "manual", "owner-approved"),
    )
    return WorkbookSnapshot(
        path="synthetic.xlsx", fingerprint_sha256="synthetic",
        month_sheets=("2026-01",), transactions=transactions,
        taxonomy_nodes=ANALYTICS_TAXONOMY, transaction_labels=labels,
    )


def synthetic_cluster_snapshot() -> WorkbookSnapshot:
    """Two repeatable synthetic text groups plus an out-of-period group."""
    transactions = []
    for index in range(6):
        transactions.append(LedgerTransaction(
            "2026-01", f"2026-01-{index + 1:02d}", f"Synthetic grocery market purchase {index}",
            None, None, 20.0, None, "2026-01", index + 4, "2026-01", f"tx-grocery-{index}",
        ))
        transactions.append(LedgerTransaction(
            "2026-01", f"2026-01-{index + 10:02d}", f"Synthetic transit ticket {index}",
            None, None, 20.0, None, "2026-01", index + 20, "2026-01", f"tx-transit-{index}",
        ))
    for index in range(3):
        transactions.append(LedgerTransaction(
            "2026-02", f"2026-02-{index + 1:02d}", f"Synthetic February bookshop {index}",
            None, None, 20.0, None, "2026-02", index + 4, "2026-02", f"tx-february-{index}",
        ))
    return WorkbookSnapshot(
        path="synthetic-clusters.xlsx",
        fingerprint_sha256="synthetic-cluster-source-v1",
        month_sheets=("2026-01", "2026-02"),
        transactions=tuple(transactions),
        taxonomy_nodes=ANALYTICS_TAXONOMY,
        merchants=(Merchant("merchant_grocery", "Synthetic grocery", True),
                   Merchant("merchant_transit", "Synthetic transit", True)),
        merchant_aliases=(MerchantAlias("alias_grocery", "merchant_grocery", "synthetic grocery market", "prefix", True),
                          MerchantAlias("alias_transit", "merchant_transit", "synthetic transit", "prefix", True)),
    )
