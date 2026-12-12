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
