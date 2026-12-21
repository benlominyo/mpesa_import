import pytest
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
    synthetic_evaluation_dataset,
    synthetic_classification_snapshot,
)


def test_training_data_contains_only_owner_approved_active_workbook_labels() -> None:
    snapshot = synthetic_classification_snapshot()
    dataset = build_reviewed_dataset(snapshot)

    assert set(dataset["transaction_id"].tolist()) == {"tx-1", "tx-2", "tx-3"}
    assert set(dataset["purpose_leaf_id"].dropna().tolist()) == {"purpose_food", "purpose_rent"}
    assert all(dataset["review_status"] == "owner-approved")


def test_retired_purpose_ancestor_excludes_approved_descendant_from_training() -> None:
    from dataclasses import replace

    snapshot = synthetic_classification_snapshot()
    taxonomy = tuple(replace(node, active=False) if node.label_id == "purpose" else node
                     for node in snapshot.taxonomy_nodes)
    dataset = build_reviewed_dataset(replace(snapshot, taxonomy_nodes=taxonomy))

    assert dataset["purpose_leaf_id"].dropna().empty


def test_small_reviewed_dataset_reports_insufficient_holdouts() -> None:
    dataset = build_reviewed_dataset(synthetic_classification_snapshot())
    dataset["normalized_group"] = dataset["description"].str.lower().str.replace(r"[^a-z0-9]+", "_", regex=True)
    report = evaluate_local_classifiers(dataset)

    assert not report.grouped_holdout
    assert not report.chronological_holdout
    assert report.grouped_reason
    assert report.chronological_reason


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


def test_unlabeled_rows_are_excluded_from_training_targets() -> None:
    dataset = synthetic_evaluation_dataset()
    dataset.loc[len(dataset)] = {
        "transaction_id": "synthetic-unlabeled",
        "description": "synthetic unlabeled other",
        "normalized_group": "synthetic unlabeled other",
        "period": "2026-05",
        "purpose_leaf_id": None,
        "tag_ids": (),
        "review_status": "owner-approved",
    }
    dataset.loc[len(dataset)] = {
        "transaction_id": "synthetic-pending",
        "description": "synthetic pending food groceries",
        "normalized_group": "synthetic pending food groceries",
        "period": "2026-05",
        "purpose_leaf_id": "purpose_food",
        "tag_ids": (),
        "review_status": "pending",
    }

    model = fit_local_classifiers(dataset)

    assert model is not None
    assert "__absent__" not in model.purpose_classes
    approved_labeled_rows = (
        dataset["purpose_leaf_id"].notna()
        & dataset["review_status"].eq("owner-approved")
    ).sum()
    assert model.purpose_training_row_count == approved_labeled_rows
    assert fit_local_classifiers(dataset.drop(columns=["review_status"])) is None


def test_grouped_and_chronological_metrics_use_held_out_predictions() -> None:
    report = evaluate_local_classifiers(synthetic_evaluation_dataset(), random_state=11)

    assert report.grouped_holdout
    assert report.chronological_holdout
    assert report.grouped_group_disjoint
    assert report.chronological_group_disjoint
    assert report.grouped_test_rows > 0
    assert report.chronological_test_rows > 0
    assert report.grouped_reason is None
    assert report.chronological_reason is None
    assert report.tag_per_label_metrics["tag_essential"]["f1"] == 1.0


def test_metrics_match_known_synthetic_predictions() -> None:
    report = evaluate_local_classifiers(synthetic_evaluation_dataset(), random_state=11)

    assert report.per_label_metrics["purpose_food"]["precision"] == 1.0
    assert report.per_label_metrics["purpose_food"]["recall"] == 1.0
    assert report.per_label_metrics["purpose_food"]["f1"] == 1.0
    assert report.per_label_metrics["purpose_rent"]["precision"] == 1.0
    assert report.per_label_metrics["purpose_rent"]["recall"] == 1.0
    assert report.per_label_metrics["purpose_rent"]["f1"] == 1.0
    assert report.macro_f1 == 1.0
    assert report.coverage > 0.0


def test_recommendation_uses_model_and_abstains_when_uncertain() -> None:
    dataset = synthetic_evaluation_dataset()
    model = fit_local_classifiers(dataset, random_state=11)
    assert model is not None

    suggestion = recommend_classification(
        "synthetic food groceries supermarket produce meals purchase",
        taxonomy=CLASSIFICATION_TAXONOMY,
        aliases=(),
        model=model,
        policy=ClassifierPolicy(),
    )
    uncertain = recommend_classification(
        "synthetic generic purchase",
        taxonomy=CLASSIFICATION_TAXONOMY,
        aliases=(),
        model=model,
        policy=ClassifierPolicy(),
    )

    assert suggestion.purpose_leaf_id == "purpose_food"
    assert suggestion.tag_ids == ("tag_essential",)
    assert suggestion.assignment_method == "model"
    assert suggestion.review_status == "pending"
    assert suggestion.confidence is not None and suggestion.confidence >= 0.5
    assert "policy" in suggestion.rationale.casefold()
    assert uncertain.review_status == "pending"
    assert uncertain.purpose_leaf_id is None
    assert "confidence" in uncertain.rationale.casefold()


def test_recommendation_does_not_suggest_inactive_model_tags() -> None:
    from finance_workflow.taxonomy import TaxonomyNode

    model = fit_local_classifiers(synthetic_evaluation_dataset(), random_state=11)
    assert model is not None
    taxonomy = tuple(
        node for node in CLASSIFICATION_TAXONOMY if node.label_id != "tag_essential"
    ) + (TaxonomyNode("tag_essential", "tag", "Essential", None, False),)

    assignment = recommend_classification(
        "synthetic food groceries supermarket produce meals purchase",
        taxonomy=taxonomy,
        aliases=(),
        model=model,
        policy=ClassifierPolicy(),
    )

    assert assignment.purpose_leaf_id == "purpose_food"
    assert assignment.tag_ids == ()
    assert assignment.review_status == "pending"


def test_recommendation_abstains_when_purpose_ancestor_is_inactive() -> None:
    from dataclasses import replace

    model = fit_local_classifiers(synthetic_evaluation_dataset(), random_state=11)
    assert model is not None
    taxonomy = tuple(replace(node, active=False) if node.label_id == "purpose" else node
                     for node in CLASSIFICATION_TAXONOMY)

    assignment = recommend_classification(
        "synthetic food groceries supermarket produce meals purchase",
        taxonomy=taxonomy,
        aliases=(),
        model=model,
        policy=ClassifierPolicy(),
    )

    assert assignment.purpose_leaf_id is None
    assert assignment.review_status == "pending"


def test_evaluation_reports_when_splits_have_insufficient_data() -> None:
    dataset = synthetic_evaluation_dataset().iloc[:2].copy()
    dataset["normalized_group"] = "one-identical-group"
    dataset["period"] = "2026-01"

    report = evaluate_local_classifiers(dataset)

    assert not report.grouped_holdout
    assert not report.chronological_holdout
    assert report.grouped_reason
    assert report.chronological_reason


def test_gated_model_assignment_is_still_pending(monkeypatch) -> None:
    import dataclasses

    from finance_workflow import classification

    model = fit_local_classifiers(synthetic_evaluation_dataset(), random_state=11)
    assert model is not None
    model = dataclasses.replace(
        model,
        calibration_error={
            **model.calibration_error,
            ("purpose", "purpose_food"): 0.0,
            ("tag", "tag_essential"): 0.0,
        },
    )
    monkeypatch.setattr(classification, "model_auto_assign_allowed", lambda *args, **kwargs: True)

    suggestion = recommend_classification(
        "synthetic food groceries supermarket produce meals purchase",
        taxonomy=CLASSIFICATION_TAXONOMY,
        aliases=(),
        model=model,
        policy=ClassifierPolicy(),
    )

    assert suggestion.review_status == "pending"
    assert "owner approval" in suggestion.rationale.casefold()


def test_random_state_must_be_an_integer() -> None:
    with pytest.raises(ValueError):
        fit_local_classifiers(synthetic_evaluation_dataset(), random_state=None)
