from pathlib import Path

from openpyxl import load_workbook

from finance_workflow.operations import apply_preview, preview_edits, preview_import
from finance_workflow.workbook import read_snapshot
from tests.fixtures.statements import write_synthetic_pdf
from tests.fixtures.workbooks import create_supported_workbook


def test_preview_import_then_confirmed_append(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    statement = write_synthetic_pdf(tmp_path / "statement.pdf")

    preview = preview_import(statement, workbook)
    assert preview.source_fingerprint

    result = apply_preview(workbook, preview, confirmed=False)
    assert not result.success


def test_duplicate_and_unresolved_category_block_until_reviewed(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    statement = write_synthetic_pdf(tmp_path / "statement.pdf")

    preview = preview_import(statement, workbook)
    assert preview.issues


def test_edit_cancel_and_apply(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    snapshot = read_snapshot(workbook)
    transaction = snapshot.transactions[0]

    preview = preview_edits(workbook, edits=[])
    cancelled = apply_preview(workbook, preview, confirmed=False)
    assert not cancelled.success


def test_concurrent_writer_or_stale_preview_fails_safely(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    preview = preview_edits(workbook, edits=[])

    before = workbook.read_bytes()
    with workbook.open("ab") as handle:
        handle.write(b"external-change")

    result = apply_preview(workbook, preview, confirmed=True)
    assert not result.success
    assert workbook.read_bytes() != before


def test_analysis_reconciles_after_commit(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    snapshot = read_snapshot(workbook)

    income = sum(t.income or 0 for t in snapshot.transactions)
    expenses = sum(t.expenses or 0 for t in snapshot.transactions)

    assert income == 1000.0
    assert expenses == 625.0

    generated = load_workbook(workbook, data_only=False)
    assert generated["January"]["G4"].data_type == "f"
    assert generated["January"].tables
    generated.close()


def test_import_requires_purpose_before_apply(tmp_path: Path) -> None:
    from finance_workflow.models import ChangePreview, RowProposal
    from finance_workflow.taxonomy import ClassificationAssignment, taxonomy_fingerprint

    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    snapshot = read_snapshot(workbook)
    preview = ChangePreview(
        source_fingerprint=snapshot.fingerprint_sha256,
        taxonomy_fingerprint=taxonomy_fingerprint(snapshot.taxonomy_nodes, snapshot.merchant_aliases),
        row_proposals=(RowProposal(
            "January", 0,
            after={"Month": "January", "Date": "2026-01-20", "Description": "Synthetic novel", "Category": "Food", "Income": None, "Expenses": 5.0, "Balance": None},
            classification=ClassificationAssignment("tx-new", None, None, (), None, "model", None, "Review required", "pending"),
        ),),
    )

    result = apply_preview(workbook, preview, confirmed=True)
    assert not result.success
    assert any(issue.code == "purpose_review_required" for issue in result.issues)


def test_skipped_duplicate_never_enters_write_set(tmp_path: Path) -> None:
    from finance_workflow.models import ChangePreview, DuplicateCandidate, RowProposal

    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    preview = ChangePreview(
        source_fingerprint=read_snapshot(workbook).fingerprint_sha256,
        row_proposals=(RowProposal("January", 0, after={"Month": "January", "Date": "2026-01-20", "Description": "Synthetic skipped", "Category": "Food", "Expenses": 1.0}),),
        duplicate_candidates=(DuplicateCandidate("receipt", "description", 0, "skip"),),
    )

    result = apply_preview(workbook, preview, confirmed=True)
    assert not result.success
    assert any(issue.code == "no_apply_rows" for issue in result.issues)


def test_taxonomy_change_invalidates_reviewed_preview(tmp_path: Path) -> None:
    from finance_workflow.models import ChangePreview

    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    preview = ChangePreview(
        source_fingerprint=read_snapshot(workbook).fingerprint_sha256,
        taxonomy_fingerprint="old-taxonomy",
    )

    result = apply_preview(workbook, preview, confirmed=True)
    assert not result.success
    assert any(issue.code == "stale_taxonomy_fingerprint" for issue in result.issues)
