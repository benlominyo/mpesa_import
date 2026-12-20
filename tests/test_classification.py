import pandas as pd

from finance_workflow.classification import (
    build_reviewed_dataset,
    evaluate_local_classifiers,
    fit_local_classifiers,
    recommend_classification,
)
from finance_workflow.taxonomy import ClassifierPolicy, MerchantAlias
from tests.fixtures.classification import (
    CLASSIFICATION_TAXONOMY,
    synthetic_classification_snapshot,
)


def test_training_data_contains_only_owner_approved_active_workbook_labels() -> None:
    snapshot = synthetic_classification_snapshot()
    dataset = build_reviewed_dataset(snapshot)

    assert set(dataset["transaction_id"].tolist()) == {"tx-1", "tx-2", "tx-3"}
    assert set(dataset["purpose_leaf_id"].dropna().tolist()) == {"purpose_food", "purpose_rent"}
    assert all(dataset["review_status"] == "owner-approved")


def test_grouped_evaluation_prevents_description_leakage() -> None:
    dataset = build_reviewed_dataset(synthetic_classification_snapshot())
    dataset["normalized_group"] = dataset["description"].str.lower().str.replace(r"[^a-z0-9]+", "_", regex=True)
    report = evaluate_local_classifiers(dataset)

    assert report.grouped_holdout
    assert report.chronological_holdout


def test_report_includes_per_label_and_coverage_metrics() -> None:
    dataset = build_reviewed_dataset(synthetic_classification_snapshot())
    report = evaluate_local_classifiers(dataset)

    assert isinstance(report.per_label_metrics, dict)
    assert 0.0 <= report.coverage <= 1.0
    assert 0.0 <= report.false_auto_assignment_rate <= 1.0


def test_classifier_abstains_for_sparse_or_unseen_examples() -> None:
    dataset = build_reviewed_dataset(synthetic_classification_snapshot())
    model = fit_local_classifiers(dataset)

    unseen = recommend_classification(
        "Completely unseen synthetic phrase",
        taxonomy=CLASSIFICATION_TAXONOMY,
        aliases=(),
        model=model,
        policy=ClassifierPolicy(),
    )
    sparse = recommend_classification(
        "Synthetic",
        taxonomy=CLASSIFICATION_TAXONOMY,
        aliases=(),
        model=None,
        policy=ClassifierPolicy(),
    )

    assert unseen.review_status == "pending"
    assert sparse.review_status == "pending"


def test_model_features_exclude_dates_amounts_balances_and_receipts() -> None:
    dataset = build_reviewed_dataset(synthetic_classification_snapshot())
    model = fit_local_classifiers(dataset)

    assert model is not None
    assert set(dataset.columns).isdisjoint({"date", "income", "expenses", "balance", "receipt_number"})


def test_model_auto_assignment_disabled_without_approved_policy() -> None:
    snapshot = synthetic_classification_snapshot()
    dataset = build_reviewed_dataset(snapshot)
    model = fit_local_classifiers(dataset)

    assignment = recommend_classification(
        "Synthetic market alpha",
        taxonomy=CLASSIFICATION_TAXONOMY,
        aliases=(MerchantAlias("alias", "merchant", "synthetic market", "prefix", True),),
        model=model,
        policy=ClassifierPolicy(),
    )

    assert assignment.review_status == "pending"
    assert assignment.assignment_method == "approved_rule"
