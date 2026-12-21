"""Taxonomy contracts and fail-closed validation for local ledger classification."""

from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
import json
from math import isfinite
from numbers import Integral, Real
from typing import Literal, Mapping, Sequence

from .models import ValidationIssue


Dimension = Literal["purpose", "tag", "flow"]
MatchType = Literal["exact", "prefix"]
ReviewStatus = Literal["pending", "owner-approved"]
AssignmentMethod = Literal["manual", "approved_rule", "model", "legacy"]


@dataclass(frozen=True)
class TaxonomyNode:
    label_id: str
    dimension: Dimension
    display_name: str
    parent_id: str | None
    active: bool


@dataclass(frozen=True)
class Merchant:
    merchant_id: str
    display_name: str
    active: bool


@dataclass(frozen=True)
class MerchantAlias:
    alias_id: str
    merchant_id: str
    normalized_pattern: str
    match_type: MatchType
    active: bool


@dataclass(frozen=True)
class TransactionLabel:
    transaction_id: str
    dimension: Dimension
    label_id: str
    assignment_method: AssignmentMethod
    review_status: str


@dataclass(frozen=True)
class ClassificationAssignment:
    transaction_id: str | None
    flow_id: str | None
    purpose_leaf_id: str | None
    tag_ids: tuple[str, ...]
    merchant_id: str | None
    assignment_method: str
    confidence: float | None
    rationale: str
    review_status: str


@dataclass(frozen=True)
class ClassifierPolicy:
    """Default-off model policy with class-specific support/risk thresholds.

    Mapping keys are ``(facet, class_id)`` pairs. Enabling the global switch is
    insufficient: a pair must also be owner-approved and have both thresholds.
    """

    allow_model_auto_assign: bool = False
    per_facet_support: Mapping[tuple[str, str], int] = field(default_factory=dict)
    measured_risk_gates: Mapping[tuple[str, str], float] = field(default_factory=dict)
    owner_approved_facet_classes: frozenset[tuple[str, str]] = frozenset()


def normalized_review_status(review_status: object) -> ReviewStatus:
    """Fail closed: only the exact owner-approved state is approved."""
    return "owner-approved" if review_status == "owner-approved" else "pending"


def model_auto_assign_allowed(
    policy: ClassifierPolicy,
    facet: str,
    class_id: str,
    *,
    support: int | None,
    measured_risk: float | None,
) -> bool:
    """Return true only for explicitly approved facet/classes with passing evidence gates."""
    key = (facet, class_id)
    if not policy.allow_model_auto_assign or key not in policy.owner_approved_facet_classes:
        return False

    minimum_support = policy.per_facet_support.get(key)
    maximum_risk = policy.measured_risk_gates.get(key)
    if (
        isinstance(minimum_support, bool)
        or not isinstance(minimum_support, Integral)
        or minimum_support < 1
        or isinstance(maximum_risk, bool)
        or not isinstance(maximum_risk, Real)
        or not isfinite(maximum_risk)
        or not 0 <= maximum_risk <= 1
    ):
        return False
    if isinstance(support, bool) or not isinstance(support, Integral) or support < minimum_support:
        return False
    if (
        isinstance(measured_risk, bool)
        or not isinstance(measured_risk, Real)
        or not isfinite(measured_risk)
        or not 0 <= measured_risk <= maximum_risk
    ):
        return False
    return True


def validate_taxonomy(nodes: Sequence[TaxonomyNode], *legacy_args: object, **legacy_kwargs: object) -> tuple[ValidationIssue, ...]:
    issues: list[ValidationIssue] = []
    by_id: dict[str, TaxonomyNode] = {}

    for node in nodes:
        if not node.label_id:
            issues.append(ValidationIssue("empty_taxonomy_id", "Taxonomy label ID is empty.", label_id=node.label_id))
            continue
        if node.label_id in by_id:
            issues.append(ValidationIssue("duplicate_taxonomy_id", "Taxonomy label ID is duplicated.", label_id=node.label_id))
            continue
        if node.dimension not in ("purpose", "tag", "flow"):
            issues.append(ValidationIssue("invalid_dimension", "Taxonomy dimension is invalid.", label_id=node.label_id))
        by_id[node.label_id] = node

    for node in nodes:
        if node.parent_id is not None:
            parent = by_id.get(node.parent_id)
            if parent is None:
                issues.append(ValidationIssue("unknown_parent", "Taxonomy parent ID is unknown.", label_id=node.label_id))
            elif not parent.active:
                issues.append(ValidationIssue("inactive_parent", "Taxonomy parent is inactive.", label_id=node.label_id))
            elif parent.dimension != node.dimension:
                issues.append(ValidationIssue("wrong_parent_dimension", "Taxonomy parent has a different dimension.", label_id=node.label_id))
            if node.dimension in ("tag", "flow"):
                issues.append(ValidationIssue("hierarchy_not_allowed", "Tags and Flow must not be hierarchical.", label_id=node.label_id))

    purpose_ids = {node.label_id for node in nodes if node.dimension == "purpose"}
    for node in nodes:
        if node.dimension != "purpose":
            continue
        seen: set[str] = set()
        current: TaxonomyNode | None = node
        while current is not None:
            if current.label_id in seen:
                issues.append(ValidationIssue("taxonomy_cycle", "Purpose taxonomy contains a cycle.", label_id=node.label_id))
                break
            seen.add(current.label_id)
            if current.parent_id is None:
                break
            current = by_id.get(current.parent_id)
            if current is not None and current.label_id not in purpose_ids:
                current = None

    return tuple(issues)


def validate_purpose_assignment(nodes: Sequence[TaxonomyNode], label_id: str) -> tuple[ValidationIssue, ...]:
    by_id = {node.label_id: node for node in nodes}
    node = by_id.get(label_id)
    if node is None:
        return (ValidationIssue("unknown_purpose", "Purpose leaf ID is unknown.", label_id=label_id),)
    if not node.active:
        return (ValidationIssue("inactive_purpose", "Purpose leaf is inactive.", label_id=label_id),)
    if node.dimension != "purpose":
        return (ValidationIssue("wrong_dimension", "Assigned ID is not a Purpose.", label_id=label_id),)
    if any(child.parent_id == label_id and child.active for child in nodes if child.dimension == "purpose"):
        return (ValidationIssue("purpose_not_leaf", "Purpose assignment requires an active leaf.", label_id=label_id),)
    return ()


def taxonomy_fingerprint(nodes: Sequence[TaxonomyNode], aliases: Sequence[MerchantAlias]) -> str:
    active_nodes = sorted(
        (
            {
                "label_id": node.label_id,
                "dimension": node.dimension,
                "display_name": node.display_name,
                "parent_id": node.parent_id,
            }
            for node in nodes
            if node.active
        ),
        key=lambda item: item["label_id"],
    )
    active_aliases = sorted(
        (
            {
                "alias_id": alias.alias_id,
                "merchant_id": alias.merchant_id,
                "normalized_pattern": alias.normalized_pattern,
                "match_type": alias.match_type,
            }
            for alias in aliases
            if alias.active
        ),
        key=lambda item: item["alias_id"],
    )
    payload = json.dumps(
        {"nodes": active_nodes, "aliases": active_aliases},
        sort_keys=True,
        ensure_ascii=True,
        separators=(",", ":"),
    )
    return sha256(payload.encode("utf-8")).hexdigest()
