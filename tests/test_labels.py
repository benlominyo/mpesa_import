import pytest

from finance_workflow import labels
from finance_workflow.labels import (
    approve_classification,
    classify_with_approved_rules,
    validate_transaction_labels,
)
from finance_workflow.models import LedgerTransaction, WorkbookSnapshot
from finance_workflow.taxonomy import (
    ClassificationAssignment,
    Merchant,
    MerchantAlias,
    TaxonomyNode,
    TransactionLabel,
)


SYNTHETIC_NODES = (
    TaxonomyNode("purpose", "purpose", "Purpose", None, True),
    TaxonomyNode("purpose_food", "purpose", "Food", "purpose", True),
    TaxonomyNode("purpose_rent", "purpose", "Rent", "purpose", True),
    TaxonomyNode("purpose_inactive", "purpose", "Inactive", "purpose", False),
    TaxonomyNode("tag_essential", "tag", "Essential", None, True),
    TaxonomyNode("tag_recurring", "tag", "Recurring", None, True),
    TaxonomyNode("flow_expense", "flow", "Expense", None, True),
)
SYNTHETIC_MERCHANTS = (Merchant("merchant_market", "Market", True),)
SYNTHETIC_ALIASES = (
    MerchantAlias("alias_market", "merchant_market", "synthetic market", "exact", True),
)


def _validate_import_assignment(*args):
    validator = getattr(labels, "validate_import_assignment", None)
    assert callable(validator), "labels.validate_import_assignment must validate reviewed imports"
    return validator(*args)


def snapshot_with_labels(labels: tuple[TransactionLabel, ...]) -> WorkbookSnapshot:
    transaction = LedgerTransaction(
        "January", "2026-01-05", "Synthetic market purchase", None,
        None, 10.0, None, "January", 4, "2026-01", "tx-1",
    )
    second_transaction = LedgerTransaction(
        "February", "2026-02-02", "Synthetic rent", None,
        None, 500.0, None, "February", 4, "2026-02", "tx-2",
    )
    return WorkbookSnapshot(
        path="synthetic.xlsx",
        fingerprint_sha256="synthetic",
        transactions=(transaction, second_transaction),
        taxonomy_nodes=SYNTHETIC_NODES,
        merchants=SYNTHETIC_MERCHANTS,
        merchant_aliases=SYNTHETIC_ALIASES,
        transaction_labels=labels,
    )


def test_pending_labels_are_excluded_from_training() -> None:
    pending = TransactionLabel("tx-1", "purpose", "purpose_food", "manual", "pending")
    snapshot = snapshot_with_labels((pending,))

    issues = validate_transaction_labels(snapshot, snapshot.transaction_labels)
    approved = tuple(label for label in snapshot.transaction_labels if label.review_status == "owner-approved")

    assert not issues
    assert approved == ()


def test_invalid_inactive_and_wrong_dimension_links_fail_closed() -> None:
    labels = (
        TransactionLabel("unknown", "purpose", "purpose_food", "manual", "owner-approved"),
        TransactionLabel("tx-1", "tag", "purpose_food", "manual", "owner-approved"),
        TransactionLabel("tx-1", "purpose", "purpose_inactive", "manual", "owner-approved"),
        TransactionLabel("tx-1", "purpose", "unknown", "manual", "approved"),
    )
    issues = validate_transaction_labels(snapshot_with_labels(labels), labels)
    codes = {issue.code for issue in issues}

    assert {"unknown_transaction", "wrong_dimension", "inactive_label", "unknown_label", "invalid_review_status"} <= codes


def test_one_purpose_leaf_allows_many_tags() -> None:
    labels = (
        TransactionLabel("tx-1", "purpose", "purpose_food", "manual", "owner-approved"),
        TransactionLabel("tx-1", "tag", "tag_essential", "manual", "owner-approved"),
        TransactionLabel("tx-1", "tag", "tag_recurring", "manual", "owner-approved"),
    )
    assert validate_transaction_labels(snapshot_with_labels(labels), labels) == ()


def test_conflicting_aliases_abstain() -> None:
    aliases = (
        MerchantAlias("alias-a", "merchant_market", "synthetic market", "exact", True),
        MerchantAlias("alias-b", "merchant_market", "synthetic", "prefix", True),
    )

    assignment = classify_with_approved_rules("Synthetic Market", aliases, SYNTHETIC_NODES)

    assert assignment.merchant_id is None
    assert assignment.review_status == "pending"
    assert "conflicting" in assignment.rationale.lower() or "ambiguous" in assignment.rationale.lower()


def test_merchant_can_have_multiple_purposes() -> None:
    first = TransactionLabel("tx-1", "purpose", "purpose_food", "approved_rule", "owner-approved")
    second = TransactionLabel("tx-2", "purpose", "purpose_rent", "approved_rule", "owner-approved")

    snapshot = snapshot_with_labels((first, second))
    assert validate_transaction_labels(snapshot, (first, second)) == ()


def test_owner_approval_is_explicit() -> None:
    assignment = ClassificationAssignment(
        "tx-1", "flow_expense", "purpose_food", ("tag_essential",),
        "merchant_market", "approved_rule", 1.0,
        "Owner review confirmed", "pending",
    )
    assert approve_classification("tx-1", assignment) == ()

    approved = ClassificationAssignment(
        "tx-1", "flow_expense", "purpose_food", ("tag_essential",),
        "merchant_market", "approved_rule", 1.0,
        "Owner review confirmed", "owner-approved",
    )
    labels = approve_classification("tx-1", approved)
    assert len(labels) == 3
    assert all(label.review_status == "owner-approved" for label in labels)


def test_import_assignment_requires_active_purpose_leaf_and_valid_selected_facets() -> None:
    assignment = ClassificationAssignment(
        "tx-1", "flow_expense", "purpose_food", ("tag_essential",),
        "merchant_market", "manual", 1.0, "Owner reviewed", "owner-approved",
    )

    assert _validate_import_assignment(assignment, SYNTHETIC_NODES, SYNTHETIC_MERCHANTS) == ()


@pytest.mark.parametrize(
    "assignment, expected_code",
    [
        (
            ClassificationAssignment("tx-1", None, None, (), None, "manual", None, "", "owner-approved"),
            "purpose_required",
        ),
        (
            ClassificationAssignment("tx-1", "flow_expense", "purpose_food", (), None, "manual", None, "", "pending"),
            "owner_approval_required",
        ),
        (
            ClassificationAssignment("tx-1", "flow_unknown", "purpose_food", (), None, "manual", None, "", "owner-approved"),
            "invalid_flow",
        ),
        (
            ClassificationAssignment("tx-1", "flow_expense", "purpose_food", ("purpose_food",), None, "manual", None, "", "owner-approved"),
            "invalid_tag",
        ),
        (
            ClassificationAssignment("tx-1", "flow_expense", "purpose", (), None, "manual", None, "", "owner-approved"),
            "purpose_not_leaf",
        ),
        (
            ClassificationAssignment("tx-1", "flow_expense", "purpose_food", (), "merchant_unknown", "manual", None, "", "owner-approved"),
            "invalid_merchant",
        ),
    ],
)
def test_import_assignment_validation_fails_closed(assignment, expected_code: str) -> None:
    issues = _validate_import_assignment(assignment, SYNTHETIC_NODES, SYNTHETIC_MERCHANTS)

    assert expected_code in {issue.code for issue in issues}


from finance_workflow.labels import validate_import_assignment, validate_transaction_labels as _validate_labels
from finance_workflow.models import LedgerTransaction, WorkbookSnapshot as _Snapshot
from finance_workflow.taxonomy import ClassificationAssignment, TaxonomyNode as _Node


def test_inactive_child_does_not_make_parent_non_leaf() -> None:
    nodes = (_Node("food", "purpose", "Food", None, True), _Node("old", "purpose", "Old", "food", False))
    assignment = ClassificationAssignment("tx-1", None, "food", (), None, "manual", 1.0, "owner", "owner-approved")
    transaction = LedgerTransaction(
        month="January", date=None, description="Synthetic", category=None, income=None, expenses=1.0,
        balance=None, source_sheet="January", source_row=5, period="2026-01", transaction_id="tx-1",
    )
    snapshot = _Snapshot(path="synthetic", fingerprint_sha256="f", transactions=(transaction,), taxonomy_nodes=nodes)

    assert validate_import_assignment(assignment, nodes, ()) == ()
    assert _validate_labels(snapshot, (TransactionLabel("tx-1", "purpose", "food", "manual", "owner-approved"),)) == ()


def test_label_issue_messages_are_specific() -> None:
    snapshot = _Snapshot(path="synthetic", fingerprint_sha256="f")

    issues = _validate_labels(snapshot, (TransactionLabel("tx-missing", "purpose", "missing", "manual", "owner-approved"),))

    assert {"Unknown transaction ID", "Unknown taxonomy label"} <= {issue.message for issue in issues}
