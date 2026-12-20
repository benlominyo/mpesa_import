"""Validation and persistence helpers for approved transaction labels."""

from __future__ import annotations

import re
from typing import Sequence

from .models import ValidationIssue, WorkbookSnapshot
from .taxonomy import (
    ClassificationAssignment,
    Merchant,
    MerchantAlias,
    TaxonomyNode,
    TransactionLabel,
    normalized_review_status,
)


def _issue(code: str, message: str, label_id: str | None = None) -> ValidationIssue:
    return ValidationIssue(code=code, message="Label validation failed.", label_id=label_id)


def _normalized_description(description: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", description.casefold()).strip()


def validate_transaction_labels(
    snapshot: WorkbookSnapshot,
    labels: Sequence[TransactionLabel],
) -> tuple[ValidationIssue, ...]:
    """Fail closed for invalid links while keeping pending labels visible."""
    issues: list[ValidationIssue] = []
    transaction_ids = {
        transaction.transaction_id
        for transaction in snapshot.transactions
        if transaction.transaction_id
    }
    nodes = {node.label_id: node for node in snapshot.taxonomy_nodes}
    purpose_seen: set[str] = set()
    flow_seen: set[str] = set()

    for label in labels:
        if label.review_status not in ("pending", "owner-approved"):
            issues.append(_issue("invalid_review_status", "Invalid label review status", label.label_id))

        if label.transaction_id not in transaction_ids:
            issues.append(_issue("unknown_transaction", "Unknown transaction ID", label.label_id))

        node = nodes.get(label.label_id)
        if node is None:
            issues.append(_issue("unknown_label", "Unknown taxonomy label", label.label_id))
            continue
        if not node.active:
            issues.append(_issue("inactive_label", "Inactive taxonomy label", label.label_id))
        if node.dimension != label.dimension:
            issues.append(_issue("wrong_dimension", "Label ID has the wrong dimension", label.label_id))

        if label.dimension == "purpose":
            if label.transaction_id in purpose_seen:
                issues.append(_issue("duplicate_purpose", "Transaction has multiple Purpose assignments", label.label_id))
            purpose_seen.add(label.transaction_id)
            if any(child.parent_id == label.label_id for child in nodes.values() if child.dimension == "purpose"):
                issues.append(_issue("purpose_not_leaf", "Purpose assignment is not a leaf", label.label_id))
        elif label.dimension == "flow":
            if label.transaction_id in flow_seen:
                issues.append(_issue("duplicate_flow", "Transaction has multiple Flow assignments", label.label_id))
            flow_seen.add(label.transaction_id)
            if node.parent_id is not None:
                issues.append(_issue("hierarchy_not_allowed", "Flow must be nonhierarchical", label.label_id))
        elif label.dimension == "tag":
            if node.parent_id is not None:
                issues.append(_issue("hierarchy_not_allowed", "Tag must be nonhierarchical", label.label_id))

    return tuple(issues)


def validate_import_assignment(
    assignment: ClassificationAssignment,
    taxonomy: Sequence[TaxonomyNode],
    merchants: Sequence[Merchant],
) -> tuple[ValidationIssue, ...]:
    """Validate an explicitly approved import assignment against live registries."""
    issues: list[ValidationIssue] = []
    if not isinstance(assignment, ClassificationAssignment):
        return (_issue("invalid_assignment", "Import classification is invalid"),)

    if assignment.review_status != "owner-approved":
        issues.append(_issue("owner_approval_required", "Import classification requires explicit owner approval"))
    if not isinstance(assignment.assignment_method, str) or assignment.assignment_method not in {"manual", "approved_rule", "model"}:
        issues.append(_issue("invalid_assignment_method", "Import classification method is invalid"))
    if not isinstance(assignment.transaction_id, str) or not assignment.transaction_id.strip():
        issues.append(_issue("transaction_id_required", "Import classification requires a stable transaction ID"))

    nodes_by_id = {node.label_id: node for node in taxonomy}
    merchants_by_id = {merchant.merchant_id: merchant for merchant in merchants}
    if len(nodes_by_id) != len(taxonomy):
        issues.append(_issue("invalid_taxonomy_registry", "Taxonomy registry contains duplicate IDs"))
    if len(merchants_by_id) != len(merchants):
        issues.append(_issue("invalid_merchant_registry", "Merchant registry contains duplicate IDs"))

    purpose_id = assignment.purpose_leaf_id
    if not isinstance(purpose_id, str) or not purpose_id.strip():
        issues.append(_issue("purpose_required", "Import classification requires an active Purpose leaf"))
    else:
        purpose = nodes_by_id.get(purpose_id)
        if purpose is None or not purpose.active or purpose.dimension != "purpose":
            issues.append(_issue("invalid_purpose", "Import Purpose is unknown, inactive, or has the wrong dimension", purpose_id))
        else:
            if any(
                child.parent_id == purpose_id and child.dimension == "purpose" and child.active
                for child in taxonomy
            ):
                issues.append(_issue("purpose_not_leaf", "Import Purpose must be an active leaf", purpose_id))
            current = purpose
            seen: set[str] = set()
            while current.parent_id is not None:
                if current.label_id in seen:
                    issues.append(_issue("invalid_purpose_path", "Import Purpose path is invalid", purpose_id))
                    break
                seen.add(current.label_id)
                parent = nodes_by_id.get(current.parent_id)
                if parent is None or not parent.active or parent.dimension != "purpose":
                    issues.append(_issue("invalid_purpose_path", "Import Purpose path is invalid", purpose_id))
                    break
                current = parent

    if assignment.flow_id is not None:
        flow = nodes_by_id.get(assignment.flow_id) if isinstance(assignment.flow_id, str) else None
        if flow is None or not flow.active or flow.dimension != "flow" or flow.parent_id is not None:
            flow_id = assignment.flow_id if isinstance(assignment.flow_id, str) else None
            issues.append(_issue("invalid_flow", "Import Flow is unknown, inactive, or invalid", flow_id))

    if not isinstance(assignment.tag_ids, (tuple, list)):
        issues.append(_issue("invalid_tags", "Import Tags are invalid"))
    else:
        seen_tags: set[str] = set()
        for tag_id in assignment.tag_ids:
            if not isinstance(tag_id, str) or not tag_id.strip():
                issues.append(_issue("invalid_tag", "Import Tag is invalid"))
                continue
            if tag_id in seen_tags:
                issues.append(_issue("duplicate_tag", "Import Tags must be unique", tag_id))
                continue
            seen_tags.add(tag_id)
            tag = nodes_by_id.get(tag_id)
            if tag is None or not tag.active or tag.dimension != "tag" or tag.parent_id is not None:
                issues.append(_issue("invalid_tag", "Import Tag is unknown, inactive, or invalid", tag_id))

    if assignment.merchant_id is not None:
        merchant = merchants_by_id.get(assignment.merchant_id) if isinstance(assignment.merchant_id, str) else None
        if merchant is None or not merchant.active:
            issues.append(_issue("invalid_merchant", "Import Merchant is unknown or inactive"))

    return tuple(issues)


def classify_with_approved_rules(
    description: str,
    aliases: Sequence[MerchantAlias],
    taxonomy: Sequence[TaxonomyNode],
) -> ClassificationAssignment:
    """Return only an unambiguous approved merchant match; aliases never imply Purpose."""
    del taxonomy
    normalized = _normalized_description(description)
    matches: list[MerchantAlias] = []

    for alias in aliases:
        if not alias.active:
            continue
        pattern = _normalized_description(alias.normalized_pattern)
        if not pattern:
            continue
        if alias.match_type == "exact" and normalized == pattern:
            matches.append(alias)
        elif alias.match_type == "prefix" and normalized.startswith(pattern):
            matches.append(alias)

    if not matches:
        return ClassificationAssignment(
            None, None, None, (), None, "approved_rule", None,
            "No unambiguous approved merchant rule matched", "pending",
        )

    merchant_ids = {match.merchant_id for match in matches}
    if len(matches) != 1 or len(merchant_ids) != 1:
        return ClassificationAssignment(
            None, None, None, (), None, "approved_rule", None,
            "Ambiguous or conflicting approved merchant rules", "pending",
        )

    match = matches[0]
    return ClassificationAssignment(
        None, None, None, (), match.merchant_id,
        "approved_rule", 1.0,
        "One unambiguous approved merchant rule matched",
        "pending",
    )


def approve_classification(
    transaction_id: str,
    assignment: ClassificationAssignment,
) -> tuple[TransactionLabel, ...]:
    """Emit owner-approved labels only after explicit approval in the assignment."""
    if normalized_review_status(assignment.review_status) != "owner-approved":
        return ()

    labels: list[TransactionLabel] = []
    if assignment.purpose_leaf_id:
        labels.append(TransactionLabel(transaction_id, "purpose", assignment.purpose_leaf_id, assignment.assignment_method, "owner-approved"))
    if assignment.flow_id:
        labels.append(TransactionLabel(transaction_id, "flow", assignment.flow_id, assignment.assignment_method, "owner-approved"))
    for tag_id in assignment.tag_ids:
        labels.append(TransactionLabel(transaction_id, "tag", tag_id, assignment.assignment_method, "owner-approved"))
    return tuple(labels)
