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


def synthetic_evaluation_dataset():
    """Rows with separable synthetic text, repeated groups, and temporal coverage."""
    import pandas as pd

    rows = []
    descriptions = {
        "purpose_food": "synthetic food groceries supermarket produce meals",
        "purpose_rent": "synthetic rent housing apartment lease landlord",
    }
    periods = tuple(f"2026-{month:02d}" for month in range(1, 9))
    for period_index, period in enumerate(periods):
        for label_id, phrase in descriptions.items():
            rows.append({
                "transaction_id": f"synthetic-{period}-{label_id}",
                "description": f"{phrase} sample{period_index}",
                "normalized_group": f"{phrase} sample{period_index}",
                "period": period,
                "purpose_leaf_id": label_id,
                "tag_ids": ("tag_essential",) if label_id == "purpose_food" else (),
                "review_status": "owner-approved",
            })
    # This repeated exact-description group must remain wholly on one side of
    # a grouped split and be excluded from the earlier side of a temporal split.
    for period in ("2026-01", "2026-08"):
        rows.append({
            "transaction_id": f"synthetic-repeat-{period}",
            "description": "synthetic food groceries supermarket produce meals recurring",
            "normalized_group": "synthetic food groceries supermarket produce meals recurring",
            "period": period,
            "purpose_leaf_id": "purpose_food",
            "tag_ids": ("tag_essential",),
            "review_status": "owner-approved",
        })
    return pd.DataFrame(rows)
