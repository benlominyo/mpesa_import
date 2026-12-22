"""Transparent purchase analytics and opt-in provisional local clustering."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence

import numpy as np
from scipy.sparse import csr_matrix, hstack

from .models import ClusterReport, FoodShareReport, LedgerTransaction, WorkbookSnapshot
from .taxonomy import TaxonomyNode


_FLOW_SEMANTICS = frozenset({"expense", "income", "transfer", "refund"})
_CLUSTER_FEATURE_MODES = frozenset({"text_merchant", "spending_pattern"})


def _approved_labels(
    snapshot: WorkbookSnapshot,
) -> tuple[dict[tuple[str | None, str], str], frozenset[tuple[str | None, str]]]:
    counts: dict[str, int] = {}
    for node in snapshot.taxonomy_nodes:
        counts[node.label_id] = counts.get(node.label_id, 0) + 1
    nodes_by_id = {
        node.label_id: node for node in snapshot.taxonomy_nodes
        if counts[node.label_id] == 1
    }

    def valid_purpose(label_id: str) -> bool:
        node = nodes_by_id.get(label_id)
        if node is None or not node.active or node.dimension != "purpose":
            return False
        if any(child.parent_id == label_id and child.dimension == "purpose" and child.active
               for child in nodes_by_id.values()):
            return False
        seen: set[str] = set()
        current = node
        while True:
            if current.label_id in seen or not current.active or current.dimension != "purpose":
                return False
            seen.add(current.label_id)
            if current.parent_id is None:
                return True
            current = nodes_by_id.get(current.parent_id)
            if current is None:
                return False

    candidates: dict[tuple[str | None, str], list[str]] = {}
    invalid: set[tuple[str | None, str]] = set()
    for label in snapshot.transaction_labels:
        if label.review_status != "owner-approved" or label.dimension not in {"purpose", "flow", "tag"}:
            continue
        key = (label.transaction_id, label.dimension)
        node = nodes_by_id.get(label.label_id)
        valid = node is not None and node.active and node.dimension == label.dimension
        if label.dimension == "purpose":
            valid = valid and valid_purpose(label.label_id)
        else:
            valid = valid and node.parent_id is None
        if valid:
            candidates.setdefault(key, []).append(label.label_id)
        else:
            invalid.add(key)

    approved: dict[tuple[str | None, str], str] = {}
    for key, label_ids in candidates.items():
        if len(label_ids) == 1 and key not in invalid:
            approved[key] = label_ids[0]
        else:
            invalid.add(key)
    invalid.update(key for key, label_ids in candidates.items() if len(label_ids) > 1)
    return approved, frozenset(invalid)


def _suppressed_food_report(period: str, reason: str) -> FoodShareReport:
    return FoodShareReport(
        period=period,
        gross_purchase_amount=0.0,
        gross_purchase_count=0,
        food_numerator_amount=0.0,
        food_numerator_count=0,
        gross_amount_share=None,
        gross_count_share=None,
        classified_only_amount_share=None,
        purpose_coverage_amount=0.0,
        purpose_coverage_count=0.0,
        excluded_income_amount=0.0,
        excluded_transfer_amount=0.0,
        excluded_refund_amount=0.0,
        suppressed_reason=reason,
    )


def _validated_flow_mapping(
    snapshot: WorkbookSnapshot, flow_mapping: Mapping[str, str] | None,
) -> tuple[dict[str, str] | None, str | None]:
    if not isinstance(flow_mapping, Mapping) or set(flow_mapping) != _FLOW_SEMANTICS:
        return None, "Provide exactly one active Flow ID for each required cash-flow semantic."
    values = [flow_mapping[key] for key in sorted(_FLOW_SEMANTICS)]
    if any(not isinstance(value, str) or not value.strip() for value in values):
        return None, "Every cash-flow semantic must map to a non-empty active Flow ID."
    if len(set(values)) != len(values):
        return None, "Cash-flow semantics must map to distinct Flow IDs."
    active_flow_ids = {
        node.label_id for node in snapshot.taxonomy_nodes
        if node.dimension == "flow" and node.active
    }
    if any(value not in active_flow_ids for value in values):
        return None, "Every cash-flow semantic must map to an active Flow taxonomy node."
    return dict(flow_mapping), None


def active_purpose_leaves_under(nodes: Sequence[TaxonomyNode], root_id: str) -> frozenset[str]:
    """Return active Purpose leaves at or below ``root_id``, following active Purpose nodes only."""
    purpose = {node.label_id: node for node in nodes if node.active and node.dimension == "purpose"}
    if root_id not in purpose:
        return frozenset()
    children: dict[str, list[str]] = {}
    for node in purpose.values():
        if node.parent_id is not None:
            children.setdefault(node.parent_id, []).append(node.label_id)
    leaves: set[str] = set()
    seen: set[str] = set()
    stack = [root_id]
    while stack:
        label_id = stack.pop()
        if label_id in seen:  # a cyclic taxonomy must not loop forever
            continue
        seen.add(label_id)
        if label_id in children:
            stack.extend(children[label_id])
        else:
            leaves.add(label_id)
    return frozenset(leaves)


def _transaction_amounts(transaction: LedgerTransaction) -> tuple[float, float]:
    income = float(transaction.income or 0.0)
    expenses = float(transaction.expenses or 0.0)
    return income, expenses


def build_food_share(
    snapshot: WorkbookSnapshot,
    *,
    period: str,
    food_purpose_ids: frozenset[str],
    flow_mapping: Mapping[str, str],
) -> FoodShareReport:
    """Build a conservative gross-purchase share using explicit Flow semantics.

    For a transaction without an approved Flow, only a single positive income
    or expense amount can safely imply ``income`` or ``expense``. Transfers and
    refunds always require an approved Flow label. Any ambiguous financial row
    suppresses the aggregate rather than quietly changing its denominator.
    """
    mapping, mapping_error = _validated_flow_mapping(snapshot, flow_mapping)
    if mapping_error:
        return _suppressed_food_report(period, mapping_error)
    assert mapping is not None
    if not any(not period or transaction.period == period for transaction in snapshot.transactions):
        return _suppressed_food_report(period, "No ledger rows for this period")
    semantic_by_flow = {flow_id: semantic for semantic, flow_id in mapping.items()}
    labels, invalid_labels = _approved_labels(snapshot)

    gross_amount = 0.0
    gross_count = 0
    food_amount = 0.0
    food_count = 0
    classified_amount = 0.0
    classified_count = 0
    excluded_income = 0.0
    excluded_transfer = 0.0
    excluded_refund = 0.0

    for transaction in snapshot.transactions:
        if period and transaction.period != period:
            continue
        income, expenses = _transaction_amounts(transaction)
        if not math.isfinite(income) or not math.isfinite(expenses):
            return _suppressed_food_report(period, "A ledger amount is not a finite number.")
        has_income = income != 0.0
        has_expenses = expenses != 0.0
        if not has_income and not has_expenses:
            continue

        flow_key = (transaction.transaction_id, "flow")
        if flow_key in invalid_labels:
            return _suppressed_food_report(period, "A transaction has an invalid or ambiguous approved Flow link.")
        flow_id = labels.get(flow_key)
        if flow_id is not None:
            semantic = semantic_by_flow.get(flow_id)
            if semantic is None:
                return _suppressed_food_report(period, "A transaction uses a Flow outside the selected semantic mapping.")
        elif has_income and not has_expenses and income > 0:
            semantic = "income"
        elif has_expenses and not has_income and expenses > 0:
            semantic = "expense"
        else:
            return _suppressed_food_report(period, "A transaction without an approved Flow has ambiguous income, expense, transfer, or refund meaning.")

        if semantic == "expense":
            if not has_expenses or has_income or expenses < 0:
                return _suppressed_food_report(period, "An expense Flow conflicts with the ledger amount columns.")
            amount = expenses
            gross_amount += amount
            gross_count += 1
            purpose_id = labels.get((transaction.transaction_id, "purpose"))
            if purpose_id:
                classified_amount += amount
                classified_count += 1
            if purpose_id in food_purpose_ids:
                food_amount += amount
                food_count += 1
        elif semantic == "income":
            if not has_income or has_expenses or income < 0:
                return _suppressed_food_report(period, "An income Flow conflicts with the ledger amount columns.")
            excluded_income += income
        elif semantic == "transfer":
            if not has_income and not has_expenses:
                return _suppressed_food_report(period, "A transfer Flow has no ledger amount.")
            excluded_transfer += abs(income) + abs(expenses)
        else:  # refund
            if not has_income and not has_expenses:
                return _suppressed_food_report(period, "A refund Flow has no ledger amount.")
            excluded_refund += abs(income) + abs(expenses)

    return FoodShareReport(
        period=period,
        gross_purchase_amount=gross_amount,
        gross_purchase_count=gross_count,
        food_numerator_amount=food_amount,
        food_numerator_count=food_count,
        gross_amount_share=food_amount / gross_amount if gross_amount > 0 else None,
        gross_count_share=food_count / gross_count if gross_count > 0 else None,
        classified_only_amount_share=food_amount / classified_amount if classified_amount > 0 else None,
        purpose_coverage_amount=classified_amount / gross_amount if gross_amount > 0 else 0.0,
        purpose_coverage_count=classified_count / gross_count if gross_count > 0 else 0.0,
        excluded_income_amount=excluded_income,
        excluded_transfer_amount=excluded_transfer,
        excluded_refund_amount=excluded_refund,
        suppressed_reason=None,
    )


def _period_transactions(snapshot: WorkbookSnapshot, period: str) -> tuple[LedgerTransaction, ...]:
    """Expense rows for the period. Clusters describe spending only, never income."""
    return tuple(
        transaction for transaction in snapshot.transactions
        if (not period or transaction.period == period)
        and float(transaction.expenses or 0.0) > 0.0
        and float(transaction.income or 0.0) == 0.0
    )


def _normalized_text(transaction: LedgerTransaction, snapshot: WorkbookSnapshot) -> str:
    normalized = " ".join(re.findall(r"[a-z0-9]+", transaction.description.casefold()))
    aliases = []
    for alias in snapshot.merchant_aliases:
        if not alias.active:
            continue
        pattern = " ".join(re.findall(r"[a-z0-9]+", alias.normalized_pattern.casefold()))
        if not pattern:
            continue
        if alias.match_type == "exact" and normalized == pattern:
            aliases.append(alias.merchant_id)
        elif alias.match_type == "prefix" and normalized.startswith(pattern):
            aliases.append(alias.merchant_id)
    # Merchant IDs act as local categorical tokens; display names and source
    # descriptions remain only in this in-memory feature-building call.
    merchant_tokens = " ".join(f"merchant_{merchant_id}" for merchant_id in sorted(set(aliases)))
    return f"{normalized} {merchant_tokens}".strip()


def _cluster_features(
    snapshot: WorkbookSnapshot,
    members: tuple[LedgerTransaction, ...],
    feature_mode: str,
):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.preprocessing import StandardScaler

    if feature_mode not in _CLUSTER_FEATURE_MODES:
        raise ValueError("feature_mode must be 'text_merchant' or 'spending_pattern'")
    texts = [_normalized_text(transaction, snapshot) for transaction in members]
    vectorizer = TfidfVectorizer(strip_accents="unicode", ngram_range=(1, 2), token_pattern=r"(?u)\b\w\w+\b")
    text_features = vectorizer.fit_transform(texts)
    if feature_mode == "text_merchant":
        return text_features

    amounts = np.asarray([
        [float(transaction.income or 0.0), float(transaction.expenses or 0.0)]
        for transaction in members
    ], dtype=float)
    scaled_amounts = StandardScaler().fit_transform(amounts)
    return hstack([text_features, csr_matrix(scaled_amounts)], format="csr")


def _suppressed_cluster_report(
    snapshot: WorkbookSnapshot,
    period: str,
    n_clusters: int,
    random_state: int,
    feature_mode: str,
    reason: str,
) -> ClusterReport:
    return ClusterReport(
        period=period,
        chosen_cluster_count=n_clusters,
        stability=None,
        quality=None,
        aggregate_descriptors=(),
        provisional=True,
        suppressed_reason=reason,
        random_state=random_state,
        feature_mode=feature_mode,
        source_fingerprint=snapshot.fingerprint_sha256,
    )


def _fit_clusters(snapshot: WorkbookSnapshot, report: ClusterReport):
    members = _period_transactions(snapshot, report.period)
    features = _cluster_features(snapshot, members, report.feature_mode)
    from sklearn.cluster import KMeans

    model = KMeans(
        n_clusters=report.chosen_cluster_count,
        random_state=report.random_state,
        n_init=10,
    )
    assignments = model.fit_predict(features)
    return members, model, assignments


def discover_clusters(
    snapshot: WorkbookSnapshot,
    *,
    period: str,
    n_clusters: int,
    random_state: int = 42,
    feature_mode: str = "text_merchant",
) -> ClusterReport:
    if feature_mode not in _CLUSTER_FEATURE_MODES:
        raise ValueError("feature_mode must be 'text_merchant' or 'spending_pattern'")
    if isinstance(random_state, bool) or not isinstance(random_state, int):
        raise ValueError("random_state must be an integer")
    members = _period_transactions(snapshot, period)
    if n_clusters < 2:
        return _suppressed_cluster_report(snapshot, period, n_clusters, random_state, feature_mode,
                                          "n_clusters must be at least 2")
    if len(members) < max(6, n_clusters * 2):
        return _suppressed_cluster_report(snapshot, period, n_clusters, random_state, feature_mode,
                                          "insufficient eligible period rows")

    draft = ClusterReport(
        period=period,
        chosen_cluster_count=n_clusters,
        stability=None,
        quality=None,
        aggregate_descriptors=(),
        provisional=True,
        suppressed_reason=None,
        random_state=random_state,
        feature_mode=feature_mode,
        source_fingerprint=snapshot.fingerprint_sha256,
    )
    try:
        members, model, assignments = _fit_clusters(snapshot, draft)
    except ValueError as exc:
        return _suppressed_cluster_report(snapshot, period, n_clusters, random_state, feature_mode,
                                          "insufficient usable text or spending features")

    descriptors = []
    for cluster_id in sorted(set(assignments.tolist())):
        cluster_members = [member for member, assigned in zip(members, assignments) if assigned == cluster_id]
        values = [abs(float(member.expenses or 0.0)) for member in cluster_members]
        descriptors.append({
            "provisional_cluster_id": f"provisional-{int(cluster_id)}",
            "member_count": len(cluster_members),
            "aggregate_mean": float(np.mean(values)) if values else 0.0,
        })
    return ClusterReport(
        period=period,
        chosen_cluster_count=n_clusters,
        stability=None,
        quality=float(model.inertia_),
        aggregate_descriptors=tuple(descriptors),
        provisional=True,
        suppressed_reason=None,
        random_state=random_state,
        feature_mode=feature_mode,
        source_fingerprint=snapshot.fingerprint_sha256,
    )


def cluster_members(
    snapshot: WorkbookSnapshot,
    report: ClusterReport,
    cluster_id: str,
) -> tuple[LedgerTransaction, ...]:
    if report.suppressed_reason:
        raise ValueError("cannot drill down into a suppressed cluster report")
    if not report.source_fingerprint or snapshot.fingerprint_sha256 != report.source_fingerprint:
        raise ValueError("cluster report source fingerprint does not match the current snapshot")
    descriptor_ids = {str(item.get("provisional_cluster_id")) for item in report.aggregate_descriptors}
    if not isinstance(cluster_id, str) or cluster_id not in descriptor_ids:
        raise ValueError("requested cluster ID is invalid for this report")
    members, _, assignments = _fit_clusters(snapshot, report)
    numeric_cluster_id = int(cluster_id.removeprefix("provisional-"))
    return tuple(
        member for member, assigned in zip(members, assignments)
        if int(assigned) == numeric_cluster_id
    )
