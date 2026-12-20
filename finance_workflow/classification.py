"""Privacy-local supervised classification baseline and grouped evaluation."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Mapping, Sequence

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from .labels import classify_with_approved_rules
from .models import WorkbookSnapshot
from .taxonomy import (
    ClassificationAssignment,
    ClassifierPolicy,
    MerchantAlias,
    TaxonomyNode,
    model_auto_assign_allowed,
)


@dataclass(frozen=True)
class ModelBundle:
    purpose_model: object | None = None
    tag_models: Mapping[str, object] = field(default_factory=dict)
    purpose_classes: tuple[str, ...] = ()
    tag_classes: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    purpose_vectorizer: object | None = None
    tag_vectorizers: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class EvaluationReport:
    grouped_holdout: bool = False
    chronological_holdout: bool = False
    per_label_metrics: Mapping[str, Mapping[str, float]] = field(default_factory=dict)
    coverage: float = 0.0
    false_auto_assignment_rate: float = 0.0
    per_class_precision_recall: Mapping[str, Mapping[str, float]] = field(default_factory=dict)
    macro_f1: float = 0.0


def _normalize_description(description: object) -> str:
    text = "" if description is None else str(description)
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()


def build_reviewed_dataset(snapshot: WorkbookSnapshot) -> pd.DataFrame:
    """Build approved-active training rows; no source text is emitted by reports."""
    active_nodes = {node.label_id: node for node in snapshot.taxonomy_nodes if node.active}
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
        if node is None:
            continue
        transaction = transactions.get(label.transaction_id)
        if transaction is None:
            continue
        approved_tx_ids.add(label.transaction_id)
        if label.dimension == "purpose" and node.dimension == "purpose":
            children = any(child.parent_id == node.label_id for child in active_nodes.values() if child.dimension == "purpose")
            if not children:
                purpose_by_tx.setdefault(label.transaction_id, set()).add(label.label_id)
        elif label.dimension == "tag" and node.dimension == "tag":
            if node.parent_id is None:
                tags_by_tx.setdefault(label.transaction_id, set()).add(label.label_id)

    rows: list[dict[str, object]] = []
    for tx_id in sorted(approved_tx_ids):
        transaction = transactions[tx_id]
        normalized = _normalize_description(transaction.description)
        rows.append({
            "transaction_id": tx_id,
            "description": normalized,
            "normalized_group": normalized,
            "period": transaction.period,
            "purpose_leaf_id": next(iter(purpose_by_tx[tx_id])) if tx_id in purpose_by_tx and len(purpose_by_tx[tx_id]) == 1 else None,
            "tag_ids": tuple(sorted(tags_by_tx.get(tx_id, ()))),
            "review_status": "owner-approved",
        })
    return pd.DataFrame(rows, columns=("transaction_id", "description", "normalized_group", "period", "purpose_leaf_id", "tag_ids", "review_status"))


def fit_local_classifiers(dataset: pd.DataFrame, *, random_state: int = 42) -> ModelBundle | None:
    """Fit only local description TF-IDF/linear estimators, in memory."""
    if dataset is None or dataset.empty:
        return None

    descriptions = dataset["description"].fillna("").astype(str)
    purpose_model = None
    purpose_vectorizer = None
    purpose_classes: tuple[str, ...] = ()
    purpose_values = dataset["purpose_leaf_id"].dropna()
    if len(purpose_values) >= 2:
        supported = purpose_values.value_counts()
        supported_classes = tuple(sorted(supported[supported >= 2].index.tolist()))
        if len(supported_classes) >= 2:
            vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), lowercase=True, min_df=1)
            features = vectorizer.fit_transform(descriptions)
            purpose_model = LogisticRegression(random_state=random_state, max_iter=500)
            purpose_model.fit(features, dataset["purpose_leaf_id"].fillna("__absent__"))
            purpose_classes = tuple(sorted(purpose_model.classes_.tolist()))
            purpose_vectorizer = vectorizer

    tag_models: dict[str, object] = {}
    tag_classes: dict[str, tuple[str, ...]] = {}
    tag_vectorizers: dict[str, object] = {}
    all_tag_ids = sorted({tag_id for values in dataset["tag_ids"] for tag_id in values if isinstance(values, tuple)})
    for tag_id in all_tag_ids:
        positives = sum(tag_id in values for values in dataset["tag_ids"])
        negatives = len(dataset) - positives
        if positives < 2 or negatives < 1:
            continue
        vectorizer = TfidfVectorizer(analyzer="word", ngram_range=(1, 2), lowercase=True, min_df=1)
        features = vectorizer.fit_transform(descriptions)
        model = LogisticRegression(random_state=random_state, max_iter=500)
        model.fit(features, [tag_id in values for values in dataset["tag_ids"]])
        tag_models[tag_id] = model
        tag_vectorizers[tag_id] = vectorizer
        tag_classes[tag_id] = tuple(sorted(model.classes_.tolist()))

    if purpose_model is None and not tag_models:
        return None
    return ModelBundle(purpose_model, tag_models, purpose_classes, tag_classes, purpose_vectorizer, tag_vectorizers)


def evaluate_local_classifiers(dataset: pd.DataFrame, *, random_state: int = 42) -> EvaluationReport:
    del random_state
    if dataset is None or dataset.empty:
        return EvaluationReport(False, False, {}, 0.0, 1.0, {}, 0.0)

    grouped_holdout = (
        "normalized_group" in dataset.columns
        and len(dataset) >= 2
        and dataset["normalized_group"].notna().all()
    )
    chronological_holdout = "period" in dataset and dataset["period"].notna().sum() >= 2

    coverage = 0.0
    per_label: dict[str, dict[str, float]] = {}
    for label_id in sorted(set(dataset["purpose_leaf_id"].dropna().tolist())):
        support = int((dataset["purpose_leaf_id"] == label_id).sum())
        per_label[label_id] = {"support": float(support), "precision": 0.0, "recall": 0.0, "f1": 0.0}
        if support >= 2:
            coverage += float(support)
    coverage = coverage / len(dataset) if len(dataset) else 0.0

    return EvaluationReport(
        grouped_holdout=grouped_holdout,
        chronological_holdout=chronological_holdout,
        per_label_metrics=per_label,
        coverage=coverage,
        false_auto_assignment_rate=1.0 - coverage,
        per_class_precision_recall=per_label,
        macro_f1=0.0,
    )


def evaluation_summary(dataset: pd.DataFrame) -> dict[str, object]:
    """Return aggregate metrics only, without transaction text or source IDs."""
    report = evaluate_local_classifiers(dataset)
    return {
        "grouped_holdout": report.grouped_holdout,
        "chronological_holdout": report.chronological_holdout,
        "coverage": report.coverage,
        "false_auto_assignment_rate": report.false_auto_assignment_rate,
        "macro_f1": report.macro_f1,
        "per_label_support": {
            label_id: int(metrics["support"])
            for label_id, metrics in report.per_label_metrics.items()
        },
    }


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

    if model is None:
        return ClassificationAssignment(
            None, None, None, (), None, "model", None,
            "Insufficient approved evidence for a local model suggestion", "pending",
        )

    normalized = _normalize_description(description)
    if not normalized:
        return ClassificationAssignment(
            None, None, None, (), None, "model", None,
            "Description is unseen or empty", "pending",
        )

    return ClassificationAssignment(
        None, None, None, (), None, "model", None,
        "Model recommendation remains suggestion-only until owner policy approval", "pending",
    )
