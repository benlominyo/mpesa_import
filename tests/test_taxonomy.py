from finance_workflow.taxonomy import (
    ClassifierPolicy,
    MerchantAlias,
    TaxonomyNode,
    TransactionLabel,
    model_auto_assign_allowed,
    normalized_review_status,
    taxonomy_fingerprint,
    validate_purpose_assignment,
    validate_taxonomy,
)
from finance_workflow.models import ValidationIssue as SharedValidationIssue
from tests.fixtures.taxonomy import SYNTHETIC_ALIASES, SYNTHETIC_TAXONOMY


def test_taxonomy_rejects_duplicate_ids_and_cycles() -> None:
    duplicate = SYNTHETIC_TAXONOMY + (TaxonomyNode("purpose_food", "purpose", "Duplicate", None, True),)
    duplicate_issue_codes = {issue.code for issue in validate_taxonomy(duplicate)}
    assert "duplicate_taxonomy_id" in duplicate_issue_codes

    cyclic = (
        TaxonomyNode("a", "purpose", "A", "b", True),
        TaxonomyNode("b", "purpose", "B", "a", True),
    )
    assert "taxonomy_cycle" in {issue.code for issue in validate_taxonomy(cyclic)}


def test_purpose_assignment_requires_active_leaf() -> None:
    assert "purpose_not_leaf" in {issue.code for issue in validate_purpose_assignment(SYNTHETIC_TAXONOMY, "purpose_house")}
    assert validate_purpose_assignment(SYNTHETIC_TAXONOMY, "purpose_house_rent") == ()
    assert "inactive_purpose" in {
        issue.code
        for issue in validate_purpose_assignment(
            SYNTHETIC_TAXONOMY + (TaxonomyNode("inactive_leaf", "purpose", "Inactive", None, False),),
            "inactive_leaf",
        )
    }


def test_tags_are_independent_nonhierarchical_labels() -> None:
    nodes = SYNTHETIC_TAXONOMY + (
        TaxonomyNode("tag_child", "tag", "Child", "tag_essential", True),
    )
    assert "hierarchy_not_allowed" in {issue.code for issue in validate_taxonomy(nodes)}


def test_invalid_review_state_is_pending() -> None:
    assert normalized_review_status("owner-approved") == "owner-approved"
    assert normalized_review_status("approved") == "pending"
    assert normalized_review_status(None) == "pending"


def test_taxonomy_fingerprint_is_stable_and_changes_on_edit() -> None:
    first = taxonomy_fingerprint(SYNTHETIC_TAXONOMY, SYNTHETIC_ALIASES)
    second = taxonomy_fingerprint(tuple(reversed(SYNTHETIC_TAXONOMY)), tuple(reversed(SYNTHETIC_ALIASES)))
    assert first == second

    edited = SYNTHETIC_TAXONOMY[:-1] + (TaxonomyNode("flow_income", "flow", "Refund", None, True),)
    assert taxonomy_fingerprint(edited, SYNTHETIC_ALIASES) != first


def test_transaction_label_records_invalid_status_without_repairing_it() -> None:
    label = TransactionLabel("tx-1", "purpose", "purpose_food", "manual", "approved")
    assert label.review_status == "approved"
    assert normalized_review_status(label.review_status) == "pending"


def test_model_auto_assignment_requires_approval_and_measured_gates() -> None:
    key = ("purpose", "purpose_food")
    policy = ClassifierPolicy(
        allow_model_auto_assign=True,
        per_facet_support={key: 20},
        measured_risk_gates={key: 0.02},
    )

    assert not model_auto_assign_allowed(policy, *key, support=30, measured_risk=0.01)

    approved_policy = ClassifierPolicy(
        allow_model_auto_assign=True,
        per_facet_support={key: 20},
        measured_risk_gates={key: 0.02},
        owner_approved_facet_classes=frozenset({key}),
    )
    missing_risk_gate = ClassifierPolicy(
        allow_model_auto_assign=True,
        per_facet_support={key: 20},
        owner_approved_facet_classes=frozenset({key}),
    )
    assert not model_auto_assign_allowed(approved_policy, *key, support=19, measured_risk=0.01)
    assert not model_auto_assign_allowed(approved_policy, *key, support=30, measured_risk=0.03)
    assert not model_auto_assign_allowed(missing_risk_gate, *key, support=30, measured_risk=0.01)
    assert not model_auto_assign_allowed(approved_policy, *key, support=None, measured_risk=None)
    assert not model_auto_assign_allowed(approved_policy, "tag", "tag_essential", support=30, measured_risk=0.01)
    assert model_auto_assign_allowed(approved_policy, *key, support=30, measured_risk=0.01)


def test_taxonomy_validation_uses_shared_issue_contract() -> None:
    issue = validate_taxonomy((TaxonomyNode("child", "purpose", "Child", "missing", True),))[0]

    assert isinstance(issue, SharedValidationIssue)
    assert issue.label_id == "child"


def test_purpose_leaf_ignores_inactive_children() -> None:
    nodes = (
        TaxonomyNode("food", "purpose", "Food", None, True),
        TaxonomyNode("old", "purpose", "Old", "food", False),
    )
    assert validate_purpose_assignment(nodes, "food") == ()
