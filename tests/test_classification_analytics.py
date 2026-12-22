import pytest
from dataclasses import replace

from finance_workflow.analytics import (
    active_purpose_leaves_under,
    build_food_share,
    cluster_members,
    discover_clusters,
)
from finance_workflow.taxonomy import TaxonomyNode as Node
from tests.fixtures.analytics import (
    ANALYTICS_FLOW_MAPPING,
    synthetic_analytics_snapshot,
    synthetic_cluster_snapshot,
)


FOOD_IDS = frozenset({"purpose_food", "purpose_food_grocery"})


def test_food_share_excludes_non_purchases_and_reports_coverage() -> None:
    report = build_food_share(synthetic_analytics_snapshot(), period="2026-01", food_purpose_ids=FOOD_IDS,
                              flow_mapping=ANALYTICS_FLOW_MAPPING)

    assert report.gross_purchase_amount == 150.0
    assert report.gross_purchase_count == 2
    assert report.food_numerator_amount == 100.0
    assert report.food_numerator_count == 1
    assert report.gross_amount_share == 100.0 / 150.0
    assert report.purpose_coverage_amount == 100.0 / 150.0


def test_unknown_purpose_stays_in_all_purchase_denominator() -> None:
    report = build_food_share(synthetic_analytics_snapshot(), period="2026-01", food_purpose_ids=FOOD_IDS,
                              flow_mapping=ANALYTICS_FLOW_MAPPING)

    assert report.gross_purchase_amount == 150.0
    assert report.food_numerator_amount == 100.0


def test_zero_denominator_is_reported_without_division_error() -> None:
    snapshot = synthetic_analytics_snapshot()
    snapshot = __import__("dataclasses").replace(snapshot, transactions=())
    report = build_food_share(snapshot, period="2026-01", food_purpose_ids=FOOD_IDS,
                              flow_mapping=ANALYTICS_FLOW_MAPPING)

    assert report.gross_purchase_amount == 0.0
    assert report.gross_amount_share is None
    assert report.gross_count_share is None


def test_refund_is_separate_with_approved_flow() -> None:
    report = build_food_share(synthetic_analytics_snapshot(), period="2026-01", food_purpose_ids=FOOD_IDS,
                              flow_mapping=ANALYTICS_FLOW_MAPPING)

    assert report.excluded_refund_amount == 25.0
    assert report.excluded_income_amount == 1000.0
    assert report.excluded_transfer_amount == 200.0


def test_kmeans_suppresses_small_periods_and_keeps_cluster_ids_provisional() -> None:
    report = discover_clusters(synthetic_analytics_snapshot(), period="2026-01", n_clusters=3)

    assert report.provisional
    assert report.suppressed_reason


def test_report_omits_transaction_details() -> None:
    report = build_food_share(synthetic_analytics_snapshot(), period="2026-01", food_purpose_ids=FOOD_IDS,
                              flow_mapping=ANALYTICS_FLOW_MAPPING)
    serialized = str(report)

    assert "Synthetic" not in serialized
    assert "tx-" not in serialized


def test_food_share_uses_owner_defined_flow_ids() -> None:
    snapshot = synthetic_analytics_snapshot()
    renamed = {
        "flow_expense": "owner-outflow",
        "flow_income": "owner-inflow",
        "flow_transfer": "owner-internal-move",
        "flow_refund": "owner-return",
    }
    snapshot = replace(
        snapshot,
        taxonomy_nodes=tuple(replace(node, label_id=renamed.get(node.label_id, node.label_id))
                             for node in snapshot.taxonomy_nodes),
        transaction_labels=tuple(replace(label, label_id=renamed.get(label.label_id, label.label_id))
                                 for label in snapshot.transaction_labels),
    )
    mapping = {"expense": "owner-outflow", "income": "owner-inflow",
               "transfer": "owner-internal-move", "refund": "owner-return"}

    report = build_food_share(snapshot, period="2026-01", food_purpose_ids=FOOD_IDS, flow_mapping=mapping)

    assert report.suppressed_reason is None
    assert report.gross_purchase_amount == 150.0
    assert report.excluded_income_amount == 1000.0
    assert report.excluded_transfer_amount == 200.0
    assert report.excluded_refund_amount == 25.0


def test_food_share_suppresses_missing_or_conflicting_flow_mapping() -> None:
    snapshot = synthetic_analytics_snapshot()

    missing = build_food_share(snapshot, period="2026-01", food_purpose_ids=FOOD_IDS,
                               flow_mapping={"expense": "flow_expense", "income": "flow_income"})
    conflicting = build_food_share(snapshot, period="2026-01", food_purpose_ids=FOOD_IDS,
                                   flow_mapping={"expense": "flow_expense", "income": "flow_expense",
                                                 "transfer": "flow_transfer", "refund": "flow_refund"})

    assert missing.suppressed_reason
    assert missing.gross_purchase_amount == 0
    assert missing.food_numerator_amount == 0
    assert conflicting.suppressed_reason
    assert conflicting.gross_purchase_amount == 0


def test_retired_purpose_ancestor_does_not_count_as_food_or_classified_coverage() -> None:
    from dataclasses import replace

    snapshot = synthetic_analytics_snapshot()
    taxonomy = tuple(replace(node, active=False) if node.label_id == "purpose_food" else node
                     for node in snapshot.taxonomy_nodes)

    report = build_food_share(replace(snapshot, taxonomy_nodes=taxonomy), period="2026-01",
                              food_purpose_ids=FOOD_IDS, flow_mapping=ANALYTICS_FLOW_MAPPING)

    assert report.suppressed_reason is None
    assert report.food_numerator_amount == 0
    assert report.purpose_coverage_amount == 0


def test_ambiguous_approved_purpose_links_do_not_count_as_classified() -> None:
    from dataclasses import replace
    from finance_workflow.taxonomy import TransactionLabel

    snapshot = synthetic_analytics_snapshot()
    labels = snapshot.transaction_labels + (
        TransactionLabel("tx-food", "purpose", "purpose_rent", "manual", "owner-approved"),
    )
    report = build_food_share(replace(snapshot, transaction_labels=labels), period="2026-01",
                              food_purpose_ids=FOOD_IDS, flow_mapping=ANALYTICS_FLOW_MAPPING)

    assert report.suppressed_reason is None
    assert report.food_numerator_amount == 0
    assert report.purpose_coverage_amount == 0


def test_food_share_infers_only_unambiguous_positive_expense_or_income() -> None:
    snapshot = synthetic_analytics_snapshot()
    labels = tuple(label for label in snapshot.transaction_labels
                   if not (label.transaction_id == "tx-unknown" and label.dimension == "flow"))
    snapshot = replace(snapshot, transaction_labels=labels)

    report = build_food_share(snapshot, period="2026-01", food_purpose_ids=FOOD_IDS,
                              flow_mapping=ANALYTICS_FLOW_MAPPING)

    assert report.suppressed_reason is None
    assert report.gross_purchase_amount == 150.0
    assert report.excluded_income_amount == 1000.0


def test_food_share_does_not_infer_refund_from_amount_sign_or_description() -> None:
    snapshot = synthetic_analytics_snapshot()
    transactions = tuple(replace(row, income=-25.0) if row.transaction_id == "tx-refund" else row
                         for row in snapshot.transactions)
    labels = tuple(label for label in snapshot.transaction_labels
                   if not (label.transaction_id == "tx-refund" and label.dimension == "flow"))
    snapshot = replace(snapshot, transactions=transactions, transaction_labels=labels)

    report = build_food_share(snapshot, period="2026-01", food_purpose_ids=FOOD_IDS,
                              flow_mapping=ANALYTICS_FLOW_MAPPING)

    assert report.suppressed_reason
    assert report.gross_purchase_amount == 0


def test_cluster_members_filters_period_and_requested_cluster() -> None:
    snapshot = synthetic_cluster_snapshot()
    report = discover_clusters(snapshot, period="2026-01", n_clusters=2)

    assert not report.suppressed_reason
    first = cluster_members(snapshot, report, "provisional-0")
    second = cluster_members(snapshot, report, "provisional-1")

    assert first and second
    assert all(row.period == "2026-01" for row in first + second)
    assert {row.transaction_id for row in first}.isdisjoint({row.transaction_id for row in second})
    assert len(first) + len(second) == 12
    assert {"grocery" in row.description.casefold() for row in first} != {"grocery" in row.description.casefold() for row in second}


def test_cluster_fit_uses_random_state(monkeypatch) -> None:
    from sklearn.cluster import KMeans as RealKMeans

    observed = []

    class RecordingKMeans:
        def __init__(self, *, n_clusters, random_state, n_init):
            observed.append(random_state)
            self.model = RealKMeans(n_clusters=n_clusters, random_state=random_state, n_init=n_init)

        def fit_predict(self, values):
            return self.model.fit_predict(values)

        @property
        def inertia_(self):
            return self.model.inertia_

    monkeypatch.setattr("sklearn.cluster.KMeans", RecordingKMeans)
    report = discover_clusters(synthetic_cluster_snapshot(), period="2026-01", n_clusters=2, random_state=17)

    assert not report.suppressed_reason
    assert observed == [17]
    assert report.random_state == 17


def test_cluster_modes_use_the_declared_features(monkeypatch) -> None:
    from sklearn.cluster import KMeans as RealKMeans
    from sklearn.feature_extraction.text import TfidfVectorizer as RealTfidfVectorizer

    feature_widths = []
    normalized_documents = []

    class RecordingKMeans:
        def __init__(self, *, n_clusters, random_state, n_init):
            self.model = RealKMeans(n_clusters=n_clusters, random_state=random_state, n_init=n_init)

        def fit_predict(self, values):
            feature_widths.append(values.shape[1])
            return self.model.fit_predict(values)

        @property
        def inertia_(self):
            return self.model.inertia_

    class RecordingVectorizer(RealTfidfVectorizer):
        def fit_transform(self, raw_documents, y=None):
            normalized_documents.extend(raw_documents)
            return super().fit_transform(raw_documents, y)

    monkeypatch.setattr("sklearn.cluster.KMeans", RecordingKMeans)
    monkeypatch.setattr("sklearn.feature_extraction.text.TfidfVectorizer", RecordingVectorizer)
    snapshot = synthetic_cluster_snapshot()
    text_report = discover_clusters(snapshot, period="2026-01", n_clusters=2, feature_mode="text_merchant")
    spending_report = discover_clusters(snapshot, period="2026-01", n_clusters=2, feature_mode="spending_pattern")

    assert text_report.feature_mode == "text_merchant"
    assert spending_report.feature_mode == "spending_pattern"
    assert feature_widths[0] > 1  # repeated normalized description vocabulary, not amount-only
    assert feature_widths[1] > feature_widths[0]  # explicit scaled spending columns
    assert any("merchant_merchant_grocery" in text for text in normalized_documents)
    serialized = repr(spending_report)
    assert "tx-grocery" not in serialized
    assert "Synthetic grocery" not in serialized


def test_cluster_members_rejects_stale_source_and_invalid_cluster() -> None:
    snapshot = synthetic_cluster_snapshot()
    report = discover_clusters(snapshot, period="2026-01", n_clusters=2)
    changed = replace(snapshot, fingerprint_sha256="different-source")

    try:
        cluster_members(changed, report, "provisional-0")
    except ValueError as exc:
        assert "source" in str(exc).casefold()
    else:
        raise AssertionError("stale source was accepted")

    try:
        cluster_members(snapshot, report, "provisional-9")
    except ValueError as exc:
        assert "cluster" in str(exc).casefold()
    else:
        raise AssertionError("invalid cluster id was accepted")


def _food_snapshot(transactions, *, flow_ids=("flow_expense", "flow_income", "flow_transfer", "flow_refund")):
    from finance_workflow.models import WorkbookSnapshot as _Snap
    from finance_workflow.taxonomy import TaxonomyNode as _Node

    semantics = ("expense", "income", "transfer", "refund")
    nodes = tuple(_Node(flow_id, "flow", semantic.title(), None, True) for flow_id, semantic in zip(flow_ids, semantics))
    return _Snap(path="synthetic", fingerprint_sha256="f", transactions=tuple(transactions), taxonomy_nodes=nodes)


def _expense(index: int, expenses: float, *, period: str = "2026-01"):
    from finance_workflow.models import LedgerTransaction as _Tx

    return _Tx(month="January", date="2026-01-05", description=f"Synthetic {index}", category=None,
               income=None, expenses=expenses, balance=None, source_sheet="January", source_row=index + 5,
               period=period, transaction_id=f"tx-food-{index}")


_FLOW_MAP = {"expense": "flow_expense", "income": "flow_income", "transfer": "flow_transfer", "refund": "flow_refund"}


def test_food_share_suppresses_non_finite_amounts() -> None:
    snapshot = _food_snapshot([_expense(1, 10.0), _expense(2, float("inf"))])

    report = build_food_share(snapshot, period="2026-01", food_purpose_ids=frozenset(), flow_mapping=_FLOW_MAP)

    assert report.suppressed_reason is not None


def test_food_share_suppresses_empty_period() -> None:
    snapshot = _food_snapshot([_expense(1, 10.0)])

    report = build_food_share(snapshot, period="2026-03", food_purpose_ids=frozenset(), flow_mapping=_FLOW_MAP)

    assert report.suppressed_reason == "No ledger rows for this period"


def test_clusters_ignore_income_rows() -> None:
    from finance_workflow.models import LedgerTransaction as _Tx

    expenses = [10.0, 12.0, 30.0, 32.0, 500.0, 510.0, 20.0, 22.0]
    labels = ["grocer", "grocer", "fuel", "fuel", "rent", "rent", "utility", "utility"]
    transactions = [
        _Tx(month="January", date="2026-01-05", description=f"synthetic {label}", category=None,
            income=None, expenses=amount, balance=None, source_sheet="January", source_row=index + 5,
            period="2026-01", transaction_id=f"tx-cluster-{index}")
        for index, (amount, label) in enumerate(zip(expenses, labels))
    ]
    transactions.append(_Tx(month="January", date="2026-01-05", description="synthetic salary", category=None,
                            income=50000.0, expenses=None, balance=None, source_sheet="January", source_row=50,
                            period="2026-01", transaction_id="tx-cluster-income"))
    snapshot = _food_snapshot(transactions)

    report = discover_clusters(snapshot, period="2026-01", n_clusters=2)

    assert sum(item["member_count"] for item in report.aggregate_descriptors) == 8
    assert all(item["aggregate_mean"] < 50000 for item in report.aggregate_descriptors)


def test_cluster_random_state_must_be_an_integer() -> None:
    snapshot = _food_snapshot([_expense(index, 10.0 + index) for index in range(8)])

    with pytest.raises(ValueError):
        discover_clusters(snapshot, period="2026-01", n_clusters=2, random_state=None)


def test_package_imports_without_matplotlib(monkeypatch) -> None:
    import importlib
    import sys

    monkeypatch.setitem(sys.modules, "matplotlib", None)
    for name in [module for module in sys.modules if module.startswith("finance_workflow")]:
        monkeypatch.delitem(sys.modules, name)

    importlib.import_module("finance_workflow")


def test_active_purpose_leaves_under_follows_active_children() -> None:
    nodes = (
        Node("root", "purpose", "Household", None, True),
        Node("food", "purpose", "Food", "root", True),
        Node("old", "purpose", "Old", "root", False),
        Node("old_child", "purpose", "Under old", "old", True),
        Node("flow_x", "flow", "X", None, True),
    )
    assert active_purpose_leaves_under(nodes, "root") == frozenset({"food"})
    assert active_purpose_leaves_under(nodes, "food") == frozenset({"food"})
    assert active_purpose_leaves_under(nodes, "old") == frozenset()
    assert active_purpose_leaves_under(nodes, "flow_x") == frozenset()
    assert active_purpose_leaves_under(nodes, "missing") == frozenset()
