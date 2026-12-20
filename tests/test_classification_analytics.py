import io

from finance_workflow.analytics import (
    build_food_share,
    discover_clusters,
    render_cluster_diagnostic,
)
from tests.fixtures.analytics import synthetic_analytics_snapshot


FOOD_IDS = frozenset({"purpose_food", "purpose_food_grocery"})


def test_food_share_excludes_non_purchases_and_reports_coverage() -> None:
    report = build_food_share(synthetic_analytics_snapshot(), period="2026-01", food_purpose_ids=FOOD_IDS)

    assert report.gross_purchase_amount == 150.0
    assert report.gross_purchase_count == 2
    assert report.food_numerator_amount == 100.0
    assert report.food_numerator_count == 1
    assert report.gross_amount_share == 100.0 / 150.0
    assert report.purpose_coverage_amount == 100.0 / 150.0


def test_unknown_purpose_stays_in_all_purchase_denominator() -> None:
    report = build_food_share(synthetic_analytics_snapshot(), period="2026-01", food_purpose_ids=FOOD_IDS)

    assert report.gross_purchase_amount == 150.0
    assert report.food_numerator_amount == 100.0


def test_zero_denominator_is_reported_without_division_error() -> None:
    snapshot = synthetic_analytics_snapshot()
    snapshot = __import__("dataclasses").replace(snapshot, transactions=())
    report = build_food_share(snapshot, period="2026-01", food_purpose_ids=FOOD_IDS)

    assert report.gross_purchase_amount == 0.0
    assert report.gross_amount_share is None
    assert report.gross_count_share is None


def test_refund_is_separate_without_approved_link() -> None:
    report = build_food_share(synthetic_analytics_snapshot(), period="2026-01", food_purpose_ids=FOOD_IDS)

    assert report.excluded_refund_amount == 25.0
    assert report.excluded_income_amount == 1000.0
    assert report.excluded_transfer_amount == 200.0


def test_kmeans_suppresses_small_periods_and_keeps_cluster_ids_provisional() -> None:
    report = discover_clusters(synthetic_analytics_snapshot(), period="2026-01", n_clusters=3)

    assert report.provisional
    assert report.suppressed_reason


def test_report_omits_transaction_details() -> None:
    report = build_food_share(synthetic_analytics_snapshot(), period="2026-01", food_purpose_ids=FOOD_IDS)
    serialized = str(report)

    assert "Synthetic" not in serialized
    assert "tx-" not in serialized


def test_cluster_diagnostic_is_in_memory_png() -> None:
    report = discover_clusters(synthetic_analytics_snapshot(), period="2026-01", n_clusters=2)
    image = render_cluster_diagnostic(report)

    assert isinstance(image, bytes)
    assert image.startswith(b"\x89PNG")
