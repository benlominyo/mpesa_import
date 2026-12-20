"""Synthetic-only classification fixtures."""

from finance_workflow.models import LedgerTransaction, WorkbookSnapshot
from finance_workflow.taxonomy import TaxonomyNode, TransactionLabel


CLASSIFICATION_TAXONOMY = (
    TaxonomyNode("purpose", "purpose", "Purpose", None, True),
    TaxonomyNode("purpose_food", "purpose", "Food", "purpose", True),
    TaxonomyNode("purpose_rent", "purpose", "Rent", "purpose", True),
    TaxonomyNode("tag_essential", "tag", "Essential", None, True),
)


def synthetic_classification_snapshot() -> WorkbookSnapshot:
    transactions = (
        LedgerTransaction("2026-01", "2026-01-05", "Synthetic market alpha", None, None, 10.0, None, "2026-01", 4, "2026-01", "tx-1"),
        LedgerTransaction("2026-02", "2026-02-05", "Synthetic market beta", None, None, 12.0, None, "2026-02", 4, "2026-02", "tx-2"),
        LedgerTransaction("2026-03", "2026-03-05", "Synthetic rent gamma", None, None, 500.0, None, "2026-03", 4, "2026-03", "tx-3"),
        LedgerTransaction("2026-03", "2026-03-06", "Synthetic rent gamma", None, None, 510.0, None, "2026-03", 5, "2026-03", "tx-4"),
    )
    labels = (
        TransactionLabel("tx-1", "purpose", "purpose_food", "manual", "owner-approved"),
        TransactionLabel("tx-1", "tag", "tag_essential", "manual", "owner-approved"),
        TransactionLabel("tx-2", "purpose", "purpose_food", "manual", "owner-approved"),
        TransactionLabel("tx-2", "tag", "tag_essential", "manual", "owner-approved"),
        TransactionLabel("tx-3", "purpose", "purpose_rent", "manual", "owner-approved"),
        TransactionLabel("tx-4", "purpose", "purpose_rent", "manual", "pending"),
    )
    return WorkbookSnapshot(
        path="synthetic.xlsx",
        fingerprint_sha256="synthetic",
        transactions=transactions,
        taxonomy_nodes=CLASSIFICATION_TAXONOMY,
        transaction_labels=labels,
    )
