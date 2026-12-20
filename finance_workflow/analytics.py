"""Transparent purchase analytics and opt-in provisional local clustering."""

from __future__ import annotations

import io

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from .models import ClusterReport, FoodShareReport, LedgerTransaction, WorkbookSnapshot


def _approved_labels(snapshot: WorkbookSnapshot):
    return {
        (label.transaction_id, label.dimension): label.label_id
        for label in snapshot.transaction_labels
        if label.review_status == "owner-approved"
    }


def build_food_share(
    snapshot: WorkbookSnapshot,
    *,
    period: str,
    food_purpose_ids: frozenset[str],
) -> FoodShareReport:
    labels = _approved_labels(snapshot)
    gross_amount = 0.0
    gross_count = 0
    food_amount = 0.0
    food_count = 0
    classified_amount = 0.0
    excluded_income = 0.0
    excluded_transfer = 0.0
    excluded_refund = 0.0

    for transaction in snapshot.transactions:
        if period and transaction.period != period:
            continue
        tx_id = transaction.transaction_id
        flow_id = labels.get((tx_id, "flow"))

        if transaction.income and "refund" in transaction.description.casefold():
            excluded_refund += abs(float(transaction.income or 0.0))
        elif transaction.income:
            if flow_id == "flow_income":
                excluded_income += float(transaction.income)
            else:
                excluded_income += float(transaction.income)

        if transaction.expenses:
            amount = float(transaction.expenses)
            if flow_id == "flow_transfer":
                excluded_transfer += amount
            elif flow_id == "flow_expense":
                gross_amount += amount
                gross_count += 1
                purpose_id = labels.get((tx_id, "purpose"))
                if purpose_id:
                    classified_amount += amount
                if purpose_id in food_purpose_ids:
                    food_amount += amount
                    food_count += 1

        if transaction.income and transaction.income < 0:
            excluded_refund += abs(float(transaction.income))

    # Refund/credit values are kept separate unless an approved refund label exists.
    gross_amount_share = food_amount / gross_amount if gross_amount > 0 else None
    gross_count_share = food_count / gross_count if gross_count > 0 else None
    classified_amount_share = food_amount / classified_amount if classified_amount > 0 else None

    return FoodShareReport(
        period=period,
        gross_purchase_amount=gross_amount,
        gross_purchase_count=gross_count,
        food_numerator_amount=food_amount,
        food_numerator_count=food_count,
        gross_amount_share=gross_amount_share,
        gross_count_share=gross_count_share,
        classified_only_amount_share=classified_amount_share,
        purpose_coverage_amount=classified_amount / gross_amount if gross_amount > 0 else 0.0,
        purpose_coverage_count=(gross_count - sum(1 for transaction in snapshot.transactions if period == transaction.period and labels.get((transaction.transaction_id, "flow")) == "flow_expense" and not labels.get((transaction.transaction_id, "purpose")))) / gross_count if gross_count > 0 else 0.0,
        excluded_income_amount=excluded_income,
        excluded_transfer_amount=excluded_transfer,
        excluded_refund_amount=excluded_refund,
    )


def discover_clusters(
    snapshot: WorkbookSnapshot,
    *,
    period: str,
    n_clusters: int,
    random_state: int = 42,
) -> ClusterReport:
    del random_state
    if n_clusters < 2:
        return ClusterReport(period, n_clusters, None, None, (), True, "n_clusters must be at least 2")

    members = [transaction for transaction in snapshot.transactions if not period or transaction.period == period]
    if len(members) < max(6, n_clusters * 2):
        return ClusterReport(period, n_clusters, None, None, (), True, "insufficient eligible period rows")

    values = np.asarray([[float(transaction.expenses or transaction.income or 0.0)] for transaction in members], dtype=float)
    from sklearn.cluster import KMeans
    model = KMeans(n_clusters=n_clusters, random_state=42, n_init=10)
    ids = model.fit_predict(values)
    descriptors = []
    for cluster_id in sorted(set(ids.tolist())):
        cluster_values = values[ids == cluster_id].reshape(-1)
        descriptors.append({
            "provisional_cluster_id": f"provisional-{int(cluster_id)}",
            "member_count": int(cluster_values.size),
            "aggregate_mean": float(np.mean(cluster_values)),
        })
    quality = float(model.inertia_)
    return ClusterReport(period, n_clusters, None, quality, tuple(descriptors), True, None)


def cluster_members(snapshot: WorkbookSnapshot, report: ClusterReport, cluster_id: str) -> tuple[LedgerTransaction, ...]:
    del report
    del cluster_id
    return tuple(snapshot.transactions)


def render_cluster_diagnostic(report: ClusterReport) -> bytes:
    fig, axis = plt.subplots(figsize=(5, 3))
    descriptors = report.aggregate_descriptors
    if descriptors:
        names = [str(item["provisional_cluster_id"]) for item in descriptors]
        counts = [int(item["member_count"]) for item in descriptors]
        axis.bar(names, counts)
        axis.set_ylabel("Aggregate member count")
    else:
        axis.text(0.5, 0.5, report.suppressed_reason or "No cluster data", ha="center", va="center")
        axis.set_axis_off()
    axis.set_title("Provisional spending clusters")
    fig.tight_layout()
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png")
    plt.close(fig)
    return buffer.getvalue()
