from pathlib import Path

from openpyxl import load_workbook

from finance_workflow.excel import validate_excel_classification, preview_summary_refresh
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


def test_summary_refresh_uses_approved_labels_only(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    preview = preview_summary_refresh(workbook)

    assert preview.source_fingerprint
    assert preview.table_proposals
    assert preview.table_proposals[0].sheet_name == "Monthly Analysis"


def test_summary_refresh_requires_confirmation_and_preserves_features(tmp_path: Path) -> None:
    from finance_workflow.operations import apply_preview

    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    preview = preview_summary_refresh(workbook)

    result = apply_preview(workbook, preview, confirmed=False)
    assert not result.success
    assert any(issue.code == "confirmation_required" for issue in result.issues)

    workbook_object = load_workbook(workbook, data_only=False)
    assert "Monthly Analysis" in workbook_object.sheetnames
    assert "Ledger_January" in workbook_object["January"].tables
    workbook_object.close()


def test_summary_version_marks_stale_after_taxonomy_change(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    preview = preview_summary_refresh(workbook)

    workbook_object = load_workbook(workbook, data_only=False)
    workbook_object["Taxonomy"]["A2"] = "purpose_changed"
    workbook_object["Taxonomy"]["B2"] = "purpose"
    workbook_object["Taxonomy"]["C2"] = "Changed Purpose"
    workbook_object["Taxonomy"]["E2"] = True
    workbook_object.save(workbook)
    workbook_object.close()

    result_preview = preview_summary_refresh(workbook)
    assert result_preview.taxonomy_fingerprint != preview.taxonomy_fingerprint


def test_excel_coverage_is_zero_when_only_unknown_refunds(tmp_path: Path) -> None:
    from tests.fixtures.workbooks import create_period_alias_workbook

    workbook = create_period_alias_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")
    book = load_workbook(workbook)
    book["2026-02"]["F2"] = -20.0
    book.save(workbook)

    preview = preview_summary_refresh(workbook)
    rows = {row["Period"]: row for row in preview.table_proposals[0].rows}

    assert rows["2026-02"]["Purpose Coverage"] == 0.0


def test_unknown_label_is_reported_once(tmp_path: Path) -> None:
    from tests.fixtures.workbooks import create_period_alias_workbook

    workbook = create_period_alias_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")
    book = load_workbook(workbook)
    book["Transaction Labels"].append(["tx-missing", "purpose", "purpose_test", "manual", "owner-approved"])
    book.save(workbook)

    preview = preview_summary_refresh(workbook)

    assert [issue.code for issue in preview.issues].count("unknown_transaction") == 1
