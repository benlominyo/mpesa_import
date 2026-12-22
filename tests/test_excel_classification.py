from pathlib import Path

from openpyxl import load_workbook

from finance_workflow.excel import validate_excel_classification
from finance_workflow.models import WorkbookSnapshot
from finance_workflow.taxonomy import TaxonomyNode, TransactionLabel
from finance_workflow.workbook import read_snapshot
from tests.fixtures.workbooks import create_supported_workbook


def test_excel_label_validation_fails_closed(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    snapshot = read_snapshot(workbook)
    bad = TransactionLabel("missing-tx", "purpose", "missing-label", "manual", "approved")

    issues = validate_excel_classification(
        WorkbookSnapshot(
            path=snapshot.path,
            fingerprint_sha256=snapshot.fingerprint_sha256,
            transactions=snapshot.transactions,
            taxonomy_nodes=(TaxonomyNode("purpose_food", "purpose", "Food", None, True),),
            transaction_labels=(bad,),
        )
    )

    assert {issue.code for issue in issues} >= {"unknown_transaction", "unknown_label", "invalid_review_status"}


def test_pending_excel_edit_does_not_train(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    snapshot = read_snapshot(workbook)
    pending = TransactionLabel("tx-jan-salary", "purpose", "purpose_food", "manual", "pending")

    issues = validate_excel_classification(
        WorkbookSnapshot(
            path=snapshot.path,
            fingerprint_sha256=snapshot.fingerprint_sha256,
            transactions=snapshot.transactions,
            taxonomy_nodes=(TaxonomyNode("purpose_food", "purpose", "Food", None, True),),
            transaction_labels=(pending,),
        )
    )

    assert any(issue.code == "pending_label" for issue in issues)


def test_owner_approved_excel_edit_enters_training_set(tmp_path: Path) -> None:
    from finance_workflow.classification import build_reviewed_dataset

    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    snapshot = read_snapshot(workbook)
    approved = TransactionLabel("tx-jan-salary", "purpose", "purpose_food", "manual", "owner-approved")
    snapshot = WorkbookSnapshot(
        path=snapshot.path,
        fingerprint_sha256=snapshot.fingerprint_sha256,
        transactions=snapshot.transactions,
        taxonomy_nodes=(TaxonomyNode("purpose_food", "purpose", "Food", None, True),),
        transaction_labels=(approved,),
    )

    dataset = build_reviewed_dataset(snapshot)
    assert "tx-jan-salary" in set(dataset["transaction_id"])
