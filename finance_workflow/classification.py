"""Privacy-local supervised classification baseline and measured evaluation."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Mapping, Sequence

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import precision_recall_fscore_support

from .labels import classify_with_approved_rules
from .models import WorkbookSnapshot
from .taxonomy import (
    ClassificationAssignment,
    ClassifierPolicy,
    MerchantAlias,
    TaxonomyNode,
    model_auto_assign_allowed,
)


_SUGGESTION_CONFIDENCE = 0.75
_AUTO_ASSIGN_CALIBRATION_ERROR = 0.10


@dataclass(frozen=True)
class ModelBundle:
    purpose_model: object | None = None
    tag_models: Mapping[str, object] = field(default_factory=dict)
    purpose_classes: tuple[str, ...] = ()
    tag_classes: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    purpose_vectorizer: object | None = None
    tag_vectorizers: Mapping[str, object] = field(default_factory=dict)
    purpose_support: Mapping[str, int] = field(default_factory=dict)
    tag_support: Mapping[str, int] = field(default_factory=dict)
    measured_risk: Mapping[tuple[str, str], float] = field(default_factory=dict)
    calibration_error: Mapping[tuple[str, str], float] = field(default_factory=dict)
    purpose_training_row_count: int = 0


@dataclass(frozen=True)
class EvaluationReport:
    grouped_holdout: bool = False
    chronological_holdout: bool = False
    per_label_metrics: Mapping[str, Mapping[str, float]] = field(default_factory=dict)
    coverage: float = 0.0
    false_auto_assignment_rate: float = 1.0
    per_class_precision_recall: Mapping[str, Mapping[str, float]] = field(default_factory=dict)
    macro_f1: float = 0.0
    grouped_metrics: Mapping[str, Mapping[str, float]] = field(default_factory=dict)
    chronological_metrics: Mapping[str, Mapping[str, float]] = field(default_factory=dict)
    tag_per_label_metrics: Mapping[str, Mapping[str, float]] = field(default_factory=dict)
    grouped_tag_metrics: Mapping[str, Mapping[str, float]] = field(default_factory=dict)
    chronological_tag_metrics: Mapping[str, Mapping[str, float]] = field(default_factory=dict)
    grouped_reason: str | None = None
    chronological_reason: str | None = None
    grouped_group_disjoint: bool = False
    chronological_group_disjoint: bool = False
    grouped_test_rows: int = 0
    chronological_test_rows: int = 0


def _normalize_description(description: object) -> str:
    text = "" if description is None else str(description)
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()


def _valid_active_purpose_leaf(label_id: str, nodes_by_id: Mapping[str, TaxonomyNode]) -> bool:
    node = nodes_by_id.get(label_id)
    if node is None or not node.active or node.dimension != "purpose":
        return False
    if any(
        child.parent_id == label_id and child.dimension == "purpose" and child.active
        for child in nodes_by_id.values()
    ):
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


def build_reviewed_dataset(snapshot: WorkbookSnapshot) -> pd.DataFrame:
    """Build rows supported by an exact owner-approved active label."""
    node_counts: dict[str, int] = {}
    for node in snapshot.taxonomy_nodes:
        node_counts[node.label_id] = node_counts.get(node.label_id, 0) + 1
    nodes_by_id = {
        node.label_id: node for node in snapshot.taxonomy_nodes
        if node_counts[node.label_id] == 1
    }
    active_nodes = {label_id: node for label_id, node in nodes_by_id.items() if node.active}
    transactions = {
        transaction.transaction_id: transaction
        for transaction in snapshot.transactions
        if transaction.transaction_id
    }

    purpose_by_tx: dict[str, set[str]] = {}
    tags_by_tx: dict[str, set[str]] = {}
    approved_tx_ids: set[str] = set()
    for label in snapshot.transaction_labels:
        if label.review_status != "owner-approved":
            continue
        node = active_nodes.get(label.label_id)
        if node is None or node.dimension != label.dimension:
            continue
        if label.transaction_id not in transactions:
            continue

        if label.dimension == "purpose":
            if _valid_active_purpose_leaf(label.label_id, active_nodes):
                purpose_by_tx.setdefault(label.transaction_id, set()).add(label.label_id)
                approved_tx_ids.add(label.transaction_id)
        elif label.dimension == "tag" and node.parent_id is None:
            tags_by_tx.setdefault(label.transaction_id, set()).add(label.label_id)
            approved_tx_ids.add(label.transaction_id)

    rows: list[dict[str, object]] = []
    for tx_id in sorted(approved_tx_ids):
        transaction = transactions[tx_id]
        normalized = _normalize_description(transaction.description)
        if not normalized:
            continue
        purposes = purpose_by_tx.get(tx_id, set())
        rows.append({
            "transaction_id": tx_id,
            "description": normalized,
            "normalized_group": normalized,
            "period": transaction.period,
            "purpose_leaf_id": next(iter(purposes)) if len(purposes) == 1 else None,
            "tag_ids": tuple(sorted(tags_by_tx.get(tx_id, ()))),
            "review_status": "owner-approved",
        })
    return pd.DataFrame(
        rows,
        columns=(
            "transaction_id", "description", "normalized_group", "period",
            "purpose_leaf_id", "tag_ids", "review_status",
        ),
    )


def _purpose_rows(dataset: pd.DataFrame | None) -> pd.DataFrame:
    if dataset is None or dataset.empty or "purpose_leaf_id" not in dataset:
        return pd.DataFrame(columns=("description", "normalized_group", "period", "purpose_leaf_id", "tag_ids"))
    frame = dataset.copy().reset_index(drop=True)
    if "description" not in frame:
        return pd.DataFrame(columns=("description", "normalized_group", "period", "purpose_leaf_id", "tag_ids"))
    if "review_status" not in frame:
        return pd.DataFrame(columns=("description", "normalized_group", "period", "purpose_leaf_id", "tag_ids"))
    frame = frame[frame["review_status"] == "owner-approved"].copy()
    frame["description"] = frame["description"].map(_normalize_description)
    frame = frame[frame["description"] != ""].copy()
    frame["purpose_leaf_id"] = frame["purpose_leaf_id"].astype("string").str.strip()
    labeled_target = frame["purpose_leaf_id"].notna() & frame["purpose_leaf_id"].ne("") & frame["purpose_leaf_id"].ne("__absent__")
    frame = frame[labeled_target].copy().reset_index(drop=True)
    if "normalized_group" not in frame:
        frame["normalized_group"] = frame["description"]
    else:
        frame["normalized_group"] = frame["normalized_group"].map(_normalize_description)
        empty_groups = frame["normalized_group"] == ""
        frame.loc[empty_groups, "normalized_group"] = frame.loc[empty_groups, "description"]
    if "period" not in frame:
        frame["period"] = None
    if "tag_ids" not in frame:
        frame["tag_ids"] = [()] * len(frame)
    frame["purpose_leaf_id"] = frame["purpose_leaf_id"].astype(str)
    return frame


def _fit_purpose_model(
    descriptions: Sequence[str], labels: Sequence[str], *, random_state: int
) -> tuple[TfidfVectorizer, LogisticRegression] | None:
    if len(set(labels)) < 2:
        return None
    vectorizer = TfidfVectorizer(
        analyzer="char_wb", ngram_range=(3, 5), lowercase=True, min_df=1,
    )
    try:
        features = vectorizer.fit_transform(descriptions)
    except ValueError:
        return None
    model = LogisticRegression(random_state=random_state, max_iter=1000)
    model.fit(features, labels)
    return vectorizer, model


def _grouped_split(
    frame: pd.DataFrame, *, random_state: int
) -> tuple[list[int] | None, list[int] | None, str | None]:
    groups = frame["normalized_group"].astype(str).to_numpy()
    labels = frame["purpose_leaf_id"].astype(str).to_numpy()
    unique_groups = set(groups)
    if len(unique_groups) < 2:
        return None, None, "Insufficient distinct description groups for grouped holdout."
    if len(set(labels)) < 2:
        return None, None, "Insufficient Purpose classes for grouped holdout."

    splitter = GroupShuffleSplit(n_splits=64, test_size=0.25, random_state=random_state)
    all_labels = set(labels)
    for train_indices, test_indices in splitter.split(frame, labels, groups):
        train_labels = set(labels[train_indices])
        test_labels = set(labels[test_indices])
        if train_labels != all_labels or test_labels != all_labels:
            continue
        if set(groups[train_indices]).isdisjoint(groups[test_indices]):
            return train_indices.tolist(), test_indices.tolist(), None
    return None, None, "No group-disjoint split contains every Purpose class in train and test."


def _chronological_split(
    frame: pd.DataFrame,
) -> tuple[list[int] | None, list[int] | None, str | None]:
    usable = frame[frame["period"].notna()].copy()
    usable["_period_key"] = usable["period"].astype(str)
    periods = sorted(usable["_period_key"].unique())
    if len(periods) < 2:
        return None, None, "Insufficient distinct periods for chronological holdout."

    target_train_periods = max(1, round(len(periods) * 0.75))
    candidate_cuts = sorted(
        range(1, len(periods)),
        key=lambda cut: (abs(cut - target_train_periods), cut),
    )
    for cut in candidate_cuts:
        boundary = periods[cut]
        train = frame.index[frame["period"].notna() & (frame["period"].astype(str) < boundary)].tolist()
        test = frame.index[frame["period"].notna() & (frame["period"].astype(str) >= boundary)].tolist()
        test_groups = set(frame.loc[test, "normalized_group"].astype(str))
        train = [index for index in train if str(frame.at[index, "normalized_group"]) not in test_groups]
        if not train or not test:
            continue
        train_labels = set(frame.loc[train, "purpose_leaf_id"].astype(str))
        test_labels = set(frame.loc[test, "purpose_leaf_id"].astype(str))
        if len(train_labels) < 2 or not test_labels:
            continue
        train_groups = set(frame.loc[train, "normalized_group"].astype(str))
        if train_groups.isdisjoint(test_groups):
            return train, test, None
    return None, None, "No chronological split has multiple train classes and group-disjoint test rows."


def _score_holdout(
    frame: pd.DataFrame,
    train_indices: Sequence[int],
    test_indices: Sequence[int],
    *,
    random_state: int,
) -> tuple[dict[str, dict[str, float]], float, float, float] | None:
    trained = _fit_purpose_model(
        frame.loc[list(train_indices), "description"].astype(str).tolist(),
        frame.loc[list(train_indices), "purpose_leaf_id"].astype(str).tolist(),
        random_state=random_state,
    )
    if trained is None:
        return None
    vectorizer, estimator = trained
    test_frame = frame.loc[list(test_indices)]
    x_test = vectorizer.transform(test_frame["description"].astype(str).tolist())
    y_true = test_frame["purpose_leaf_id"].astype(str).to_numpy()
    y_pred = estimator.predict(x_test)
    probabilities = estimator.predict_proba(x_test)
    confidence = probabilities.max(axis=1)

    labels = sorted(set(y_true) | set(y_pred))
    precision, recall, f1, support = precision_recall_fscore_support(
        y_true, y_pred, labels=labels, average=None, zero_division=0,
    )
    per_label: dict[str, dict[str, float]] = {}
    for index, label in enumerate(labels):
        predicted_mask = y_pred == label
        if predicted_mask.any():
            class_accuracy = float((y_true[predicted_mask] == label).mean())
            mean_confidence = float(confidence[predicted_mask].mean())
            calibration_error: float | None = abs(class_accuracy - mean_confidence)
        else:
            calibration_error = None
        per_label[label] = {
            "support": float(support[index]),
            "precision": float(precision[index]),
            "recall": float(recall[index]),
            "f1": float(f1[index]),
        }
        if calibration_error is not None:
            per_label[label]["calibration_error"] = calibration_error

    macro_f1 = float(f1.mean()) if len(f1) else 0.0
    covered = confidence >= _SUGGESTION_CONFIDENCE
    coverage = float(covered.mean()) if len(covered) else 0.0
    false_auto_rate = (
        float((y_pred[covered] != y_true[covered]).mean())
        if covered.any()
        else 1.0
    )
    return per_label, macro_f1, coverage, false_auto_rate


def _score_tag_holdout(
    frame: pd.DataFrame,
    train_indices: Sequence[int],
    test_indices: Sequence[int],
    *,
    random_state: int,
) -> dict[str, dict[str, float]]:
    """Evaluate each supported binary Tag estimator on the same held-out rows."""
    def values_for(index: int) -> set[str]:
        values = frame.at[index, "tag_ids"]
        return set(values) if isinstance(values, (tuple, list, set, frozenset)) else set()

    train_tags = {index: values_for(index) for index in train_indices}
    test_tags = {index: values_for(index) for index in test_indices}
    tag_ids = sorted({tag for values in (*train_tags.values(), *test_tags.values()) for tag in values})
    descriptions = frame.loc[list(train_indices), "description"].astype(str).tolist()
    test_descriptions = frame.loc[list(test_indices), "description"].astype(str).tolist()
    results: dict[str, dict[str, float]] = {}

    for tag_id in tag_ids:
        y_train = [tag_id in train_tags[index] for index in train_indices]
        positives = sum(y_train)
        negatives = len(y_train) - positives
        if positives < 2 or negatives < 2:
            continue
        vectorizer = TfidfVectorizer(
            analyzer="word", ngram_range=(1, 2), lowercase=True, min_df=1,
        )
        try:
            x_train = vectorizer.fit_transform(descriptions)
            x_test = vectorizer.transform(test_descriptions)
        except ValueError:
            continue
        estimator = LogisticRegression(random_state=random_state, max_iter=1000)
        estimator.fit(x_train, y_train)
        classes = tuple(str(value).casefold() for value in estimator.classes_)
        positive_index = next((index for index, value in enumerate(classes) if value == "true"), None)
        if positive_index is None:
            continue
        probabilities = estimator.predict_proba(x_test)[:, positive_index]
        y_true = [tag_id in test_tags[index] for index in test_indices]
        y_pred = probabilities >= _SUGGESTION_CONFIDENCE
        true_positive = sum(actual and predicted for actual, predicted in zip(y_true, y_pred))
        false_positive = sum((not actual) and predicted for actual, predicted in zip(y_true, y_pred))
        false_negative = sum(actual and (not predicted) for actual, predicted in zip(y_true, y_pred))
        precision = true_positive / (true_positive + false_positive) if true_positive + false_positive else 0.0
        recall = true_positive / (true_positive + false_negative) if true_positive + false_negative else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        metrics = {
            "support": float(sum(y_true)),
            "precision": float(precision),
            "recall": float(recall),
            "f1": float(f1),
        }
        predicted_probabilities = probabilities[y_pred]
        if len(predicted_probabilities):
            metrics["calibration_error"] = abs(
                precision - float(predicted_probabilities.mean())
            )
        results[tag_id] = metrics
    return results


def _risk_and_calibration(
    purpose_metrics: Mapping[str, Mapping[str, float]],
    tag_metrics: Mapping[str, Mapping[str, float]],
) -> tuple[dict[tuple[str, str], float], dict[tuple[str, str], float]]:
    risk: dict[tuple[str, str], float] = {}
    calibration: dict[tuple[str, str], float] = {}
    for label_id, values in purpose_metrics.items():
        if values.get("support", 0.0) > 0:
            risk[("purpose", label_id)] = 1.0 - values["precision"]
        if "calibration_error" in values:
            calibration[("purpose", label_id)] = values["calibration_error"]
    for label_id, values in tag_metrics.items():
        if values.get("support", 0.0) > 0 and "calibration_error" in values:
            risk[("tag", label_id)] = 1.0 - values["precision"]
            calibration[("tag", label_id)] = values["calibration_error"]
    return risk, calibration


def fit_local_classifiers(dataset: pd.DataFrame, *, random_state: int = 42) -> ModelBundle | None:
    """Fit local in-memory estimators from rows with an approved Purpose target."""
    if isinstance(random_state, bool) or not isinstance(random_state, int):
        raise ValueError("random_state must be an integer")
    frame = _purpose_rows(dataset)
    if frame.empty:
        return None
    descriptions = frame["description"].astype(str).tolist()
    purpose_values = frame["purpose_leaf_id"].astype(str).tolist()
    purpose_support = {str(label): int(count) for label, count in frame["purpose_leaf_id"].value_counts().items()}
    trained = _fit_purpose_model(descriptions, purpose_values, random_state=random_state)
    purpose_model = trained[1] if trained else None
    purpose_vectorizer = trained[0] if trained else None

    tag_models: dict[str, object] = {}
    tag_classes: dict[str, tuple[str, ...]] = {}
    tag_vectorizers: dict[str, object] = {}
    tag_support: dict[str, int] = {}
    if "tag_ids" in frame:
        tag_sets = [
            set(values) if isinstance(values, (tuple, list, set, frozenset)) else set()
            for values in frame["tag_ids"]
        ]
        all_tag_ids = sorted({tag_id for values in tag_sets for tag_id in values})
        for tag_id in all_tag_ids:
            positives = sum(tag_id in values for values in tag_sets)
            negatives = len(frame) - positives
            if positives < 2 or negatives < 2:
                continue
            vectorizer = TfidfVectorizer(
                analyzer="word", ngram_range=(1, 2), lowercase=True, min_df=1,
            )
            try:
                features = vectorizer.fit_transform(descriptions)
            except ValueError:
                continue
            model = LogisticRegression(random_state=random_state, max_iter=1000)
            model.fit(features, [tag_id in values for values in tag_sets])
            tag_models[tag_id] = model
            tag_vectorizers[tag_id] = vectorizer
            tag_classes[tag_id] = tuple(str(value) for value in model.classes_)
            tag_support[tag_id] = positives

    if purpose_model is None and not tag_models:
        return None

    report = evaluate_local_classifiers(frame, random_state=random_state)
    risk, calibration = _risk_and_calibration(
        report.per_label_metrics, report.tag_per_label_metrics,
    )
    return ModelBundle(
        purpose_model=purpose_model,
        tag_models=tag_models,
        purpose_classes=tuple(str(value) for value in purpose_model.classes_) if purpose_model is not None else (),
        tag_classes=tag_classes,
        purpose_vectorizer=purpose_vectorizer,
        tag_vectorizers=tag_vectorizers,
        purpose_support=purpose_support,
        tag_support=tag_support,
        measured_risk=risk,
        calibration_error=calibration,
        purpose_training_row_count=len(frame),
    )


def evaluate_local_classifiers(dataset: pd.DataFrame, *, random_state: int = 42) -> EvaluationReport:
    """Measure held-out predictions using group-disjoint and temporal splits."""
    frame = _purpose_rows(dataset)
    if frame.empty:
        reason = "No approved Purpose-labeled rows are available for evaluation."
        return EvaluationReport(grouped_reason=reason, chronological_reason=reason)

    grouped_train, grouped_test, grouped_reason = _grouped_split(frame, random_state=random_state)
    grouped_result = None
    grouped_tag_metrics: dict[str, dict[str, float]] = {}
    grouped_group_disjoint = False
    if grouped_train is not None and grouped_test is not None:
        grouped_group_disjoint = set(
            frame.loc[grouped_train, "normalized_group"].astype(str)
        ).isdisjoint(set(frame.loc[grouped_test, "normalized_group"].astype(str)))
        if grouped_group_disjoint:
            grouped_result = _score_holdout(frame, grouped_train, grouped_test, random_state=random_state)
            grouped_tag_metrics = _score_tag_holdout(
                frame, grouped_train, grouped_test, random_state=random_state,
            )
            if grouped_result is None:
                grouped_reason = "Grouped training data cannot fit a multi-class Purpose estimator."
        else:
            grouped_reason = "The proposed grouped holdout contains overlapping description groups."

    chronological_train, chronological_test, chronological_reason = _chronological_split(frame)
    chronological_result = None
    chronological_tag_metrics: dict[str, dict[str, float]] = {}
    chronological_group_disjoint = False
    if chronological_train is not None and chronological_test is not None:
        chronological_group_disjoint = set(
            frame.loc[chronological_train, "normalized_group"].astype(str)
        ).isdisjoint(set(frame.loc[chronological_test, "normalized_group"].astype(str)))
        if chronological_group_disjoint:
            chronological_result = _score_holdout(
                frame, chronological_train, chronological_test, random_state=random_state,
            )
            chronological_tag_metrics = _score_tag_holdout(
                frame, chronological_train, chronological_test, random_state=random_state,
            )
            if chronological_result is None:
                chronological_reason = "Chronological training data cannot fit a multi-class Purpose estimator."
        else:
            chronological_reason = "The proposed chronological holdout contains overlapping description groups."

    primary = grouped_result or chronological_result
    if primary is None:
        per_label: dict[str, dict[str, float]] = {}
        macro_f1 = coverage = 0.0
        false_auto_rate = 1.0
    else:
        per_label, macro_f1, coverage, false_auto_rate = primary
    tag_per_label = grouped_tag_metrics or chronological_tag_metrics

    return EvaluationReport(
        grouped_holdout=grouped_result is not None,
        chronological_holdout=chronological_result is not None,
        per_label_metrics=per_label,
        coverage=coverage,
        false_auto_assignment_rate=false_auto_rate,
        per_class_precision_recall=per_label,
        macro_f1=macro_f1,
        grouped_metrics=grouped_result[0] if grouped_result is not None else {},
        chronological_metrics=chronological_result[0] if chronological_result is not None else {},
        tag_per_label_metrics=tag_per_label,
        grouped_tag_metrics=grouped_tag_metrics,
        chronological_tag_metrics=chronological_tag_metrics,
        grouped_reason=grouped_reason,
        chronological_reason=chronological_reason,
        grouped_group_disjoint=grouped_group_disjoint,
        chronological_group_disjoint=chronological_group_disjoint,
        grouped_test_rows=len(grouped_test) if grouped_result is not None and grouped_test is not None else 0,
        chronological_test_rows=(
            len(chronological_test)
            if chronological_result is not None and chronological_test is not None
            else 0
        ),
    )


def evaluation_summary(dataset: pd.DataFrame) -> dict[str, object]:
    """Return privacy-minimized aggregate metrics, without transaction text or IDs."""
    report = evaluate_local_classifiers(dataset)
    return {
        "grouped_holdout": report.grouped_holdout,
        "chronological_holdout": report.chronological_holdout,
        "grouped_reason": report.grouped_reason,
        "chronological_reason": report.chronological_reason,
        "coverage": report.coverage,
        "false_auto_assignment_rate": report.false_auto_assignment_rate,
        "macro_f1": report.macro_f1,
        "per_label_metrics": {
            label_id: {key: value for key, value in metrics.items()}
            for label_id, metrics in report.per_label_metrics.items()
        },
        "tag_per_label_metrics": {
            label_id: {key: value for key, value in metrics.items()}
            for label_id, metrics in report.tag_per_label_metrics.items()
        },
    }


def _pending_model_assignment(
    rationale: str, *, confidence: float | None = None, purpose_leaf_id: str | None = None,
    tag_ids: tuple[str, ...] = (),
) -> ClassificationAssignment:
    return ClassificationAssignment(
        None, None, purpose_leaf_id, tag_ids, None, "model", confidence,
        rationale, "pending",
    )


def recommend_classification(
    description: str,
    *,
    taxonomy: Sequence[TaxonomyNode],
    aliases: Sequence[MerchantAlias],
    model: ModelBundle | None,
    policy: ClassifierPolicy,
) -> ClassificationAssignment:
    rule = classify_with_approved_rules(description, aliases, taxonomy)
    if rule.merchant_id:
        return rule

    taxonomy_counts: dict[str, int] = {}
    for node in taxonomy:
        taxonomy_counts[node.label_id] = taxonomy_counts.get(node.label_id, 0) + 1
    taxonomy_by_id = {
        node.label_id: node for node in taxonomy
        if taxonomy_counts[node.label_id] == 1
    }
    active_purpose_leaves = {
        node.label_id for node in taxonomy_by_id.values()
        if _valid_active_purpose_leaf(node.label_id, taxonomy_by_id)
    }
    active_tags = {
        node.label_id
        for node in taxonomy
        if node.active and node.dimension == "tag" and node.parent_id is None
    }
    if model is None or model.purpose_model is None or model.purpose_vectorizer is None:
        return _pending_model_assignment("Insufficient approved evidence for a local Purpose model.")

    normalized = _normalize_description(description)
    if not normalized:
        return _pending_model_assignment("Description is empty; confidence evidence is unavailable.")

    feature = model.purpose_vectorizer.transform([normalized])
    scores = model.purpose_model.predict_proba(feature)[0]
    model_classes = tuple(str(value) for value in model.purpose_model.classes_)
    eligible = [
        (float(score), label_id)
        for label_id, score in zip(model_classes, scores)
        if label_id in active_purpose_leaves
    ]
    if not eligible:
        return _pending_model_assignment("No supported active Purpose class is available for this model.")
    confidence, purpose_leaf_id = max(eligible)
    if float(feature.sum()) == 0.0 or confidence < _SUGGESTION_CONFIDENCE:
        return _pending_model_assignment(
            "No Purpose prediction exceeded the local confidence threshold; owner review is required.",
            confidence=confidence,
        )

    tag_suggestions: list[str] = []
    for tag_id, tag_model in model.tag_models.items():
        if tag_id not in active_tags:
            continue
        vectorizer = model.tag_vectorizers.get(tag_id)
        if vectorizer is None:
            continue
        tag_probability = tag_model.predict_proba(vectorizer.transform([normalized]))[0]
        classes = tuple(str(value) for value in tag_model.classes_)
        positive_index = next((i for i, value in enumerate(classes) if value.casefold() == "true"), None)
        if positive_index is not None and float(tag_probability[positive_index]) >= _SUGGESTION_CONFIDENCE:
            tag_suggestions.append(tag_id)

    purpose_key = ("purpose", purpose_leaf_id)
    purpose_support = model.purpose_support.get(purpose_leaf_id)
    purpose_risk = model.measured_risk.get(purpose_key)
    purpose_calibration = model.calibration_error.get(purpose_key)
    purpose_calibrated = (
        purpose_calibration is not None
        and purpose_calibration <= _AUTO_ASSIGN_CALIBRATION_ERROR
    )
    purpose_allowed = (
        purpose_calibrated
        and model_auto_assign_allowed(
            policy,
            "purpose",
            purpose_leaf_id,
            support=purpose_support,
            measured_risk=purpose_risk,
        )
    )
    tags_allowed = True
    for tag_id in tag_suggestions:
        tag_key = ("tag", tag_id)
        tag_calibration = model.calibration_error.get(tag_key)
        tags_allowed = tags_allowed and (
            tag_calibration is not None
            and tag_calibration <= _AUTO_ASSIGN_CALIBRATION_ERROR
            and model_auto_assign_allowed(
                policy,
                "tag",
                tag_id,
                support=model.tag_support.get(tag_id),
                measured_risk=model.measured_risk.get(tag_key),
            )
        )

    if purpose_allowed and tags_allowed:
        # Passing the policy gates never approves a suggestion; an owner must still approve it.
        return ClassificationAssignment(
            None, None, purpose_leaf_id, tuple(sorted(tag_suggestions)), None,
            "model", confidence,
            "Model assignment passed owner-approved gates; owner approval is still required.",
            "pending",
        )

    missing_evidence = []
    if not purpose_calibrated:
        missing_evidence.append("class-specific calibration evidence is insufficient")
    if not model_auto_assign_allowed(
        policy, "purpose", purpose_leaf_id,
        support=purpose_support, measured_risk=purpose_risk,
    ):
        missing_evidence.append("the owner-approved Purpose policy/support/risk gate is not satisfied")
    if tag_suggestions and not tags_allowed:
        missing_evidence.append("one or more suggested Tags lack passing policy evidence")
    return _pending_model_assignment(
        "Model suggestion only: " + "; ".join(missing_evidence) + ".",
        confidence=confidence,
        purpose_leaf_id=purpose_leaf_id,
        tag_ids=tuple(sorted(tag_suggestions)),
    )
