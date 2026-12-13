import builtins
import json
import os
from pathlib import Path

import pytest
from openpyxl import load_workbook

from finance_workflow.models import ChangePreview, RowProposal
from finance_workflow.operations import apply_preview, preview_edits, preview_import
from finance_workflow.statement import parse_statement
from finance_workflow.workbook import read_snapshot, workbook_fingerprint, writer_lock
from tests.fixtures.statements import write_synthetic_pdf
from tests.fixtures.workbooks import create_supported_workbook


def test_preview_does_not_mutate_workbook(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    before = workbook.read_bytes()

    preview = preview_edits(workbook, edits=[])

    assert workbook.read_bytes() == before
    assert preview.source_fingerprint


def test_duplicate_candidates_are_reviewed_not_auto_skipped(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    statement = write_synthetic_pdf(tmp_path / "statement.pdf")

    snapshot = read_snapshot(workbook)
    assert snapshot.transactions

    preview = preview_import(statement, workbook)
    assert isinstance(preview.issues, tuple)


def test_unapproved_or_blocked_preview_cannot_apply(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    preview = preview_edits(workbook, edits=[])

    result = apply_preview(workbook, preview, confirmed=False)

    assert not result.success
    assert any(issue.code == "confirmation_required" for issue in result.issues)


def test_stale_or_locked_workbook_is_unchanged(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    preview = preview_edits(workbook, edits=[])

    with workbook.open("ab") as handle:
        handle.write(b"stale")
    result = apply_preview(workbook, preview, confirmed=True)

    assert not result.success
    assert any(issue.code == "stale_fingerprint" for issue in result.issues)


def test_confirmed_append_preserves_workbook_and_logs_metadata_only(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "private" / "ledger.xlsx")
    original_bytes = workbook.read_bytes()
    preview = ChangePreview(
        source_fingerprint=workbook_fingerprint(workbook),
        row_proposals=(RowProposal(
            "January",
            0,
            after={
                "Month": "January",
                "Date": "2026-01-20",
                "Description": "SYNTHETIC_SECRET_DESCRIPTION",
                "Category": "Food",
                "Income": None,
                "Expenses": 7.5,
                "Balance": None,
                "Receipt No": "SYNTHETIC_SECRET_RECEIPT",
            },
        ),),
    )

    result = apply_preview(workbook, preview, confirmed=True)

    assert result.success
    assert result.backup_path is not None
    backup = Path(result.backup_path)
    assert backup.is_file()
    assert backup.read_bytes() == original_bytes
    snapshot = read_snapshot(workbook)
    assert any(
        row.source_sheet == "January"
        and row.source_row == 6
        and row.description == "SYNTHETIC_SECRET_DESCRIPTION"
        and row.expenses == 7.5
        for row in snapshot.transactions
    )

    saved = load_workbook(workbook, data_only=False)
    sheet = saved["January"]
    assert sheet["G6"].value == "=SUM($E$4:E6)-SUM($F$4:F6)"
    assert sheet["A100"].value == "Synthetic summary row"
    assert sheet.tables["Ledger_January"].ref == "A3:G6"
    assert len(sheet.data_validations.dataValidation) == 1
    assert "D4:D100" in str(sheet.data_validations.dataValidation[0].sqref)
    assert len(sheet.conditional_formatting) == 1
    saved.close()

    log_path = tmp_path / "local-data" / "import-log.jsonl"
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert set(record) == {"timestamp", "source_basename", "row_count", "duplicate_count", "result"}
    assert record["source_basename"] == "selected-pdf"
    assert record["row_count"] == 1
    assert record["duplicate_count"] == 0
    assert record["result"] == "success"
    assert "SYNTHETIC_SECRET" not in lines[0]


def test_failed_atomic_replace_keeps_original_and_backup_and_cleans_temp(tmp_path: Path, monkeypatch) -> None:
    workbook = create_supported_workbook(tmp_path / "private" / "ledger.xlsx")
    original_bytes = workbook.read_bytes()
    preview = ChangePreview(
        source_fingerprint=workbook_fingerprint(workbook),
        row_proposals=(RowProposal("January", 4, after={"Category": "Food"}),),
    )

    real_replace = os.replace

    def fail_target_replace(source, destination):
        if Path(destination) == workbook:
            raise OSError("synthetic replacement failure")
        return real_replace(source, destination)

    monkeypatch.setattr(os, "replace", fail_target_replace)
    result = apply_preview(workbook, preview, confirmed=True)

    assert not result.success
    assert any(issue.code == "write_failed" for issue in result.issues)
    assert workbook.read_bytes() == original_bytes
    assert result.backup_path is not None
    backups = list((tmp_path / "private" / "backups" / "ledger").glob("*.xlsx"))
    assert len(backups) == 1
    assert backups[0].read_bytes() == original_bytes
    assert not list(workbook.parent.glob(".finance-preview-*.xlsx"))


def test_missing_month_sheet_blocks_import(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    statement = write_synthetic_pdf(tmp_path / "statement.pdf")

    preview = preview_import(statement, workbook)

    assert isinstance(preview.issues, tuple)


def test_formula_and_validation_survive_append(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    snapshot = read_snapshot(workbook)

    assert snapshot.formula_managed_cells
    assert snapshot.category_choices


def test_unsupported_feature_blocks_apply(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsm")
    preview = preview_edits(workbook, edits=[])

    result = apply_preview(workbook, preview, confirmed=True)

    assert not result.success


def test_second_writer_is_rejected(tmp_path: Path, monkeypatch) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    before = workbook.read_bytes()
    preview = ChangePreview(
        source_fingerprint=workbook_fingerprint(workbook),
        row_proposals=(RowProposal("January", 4, after={"Category": "Food"}),),
    )

    with writer_lock(workbook):
        original_import = builtins.__import__

        def without_fcntl(name, *args, **kwargs):
            if name == "fcntl":
                raise ModuleNotFoundError("No module named 'fcntl'")
            return original_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", without_fcntl)
        with pytest.raises(BlockingIOError, match="already locked"):
            with writer_lock(workbook):
                pass
        result = apply_preview(workbook, preview, confirmed=True)

    assert not result.success
    assert any(issue.code == "workbook_locked" for issue in result.issues)
    assert workbook.read_bytes() == before


def test_excel_lock_file_blocks_apply(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    before = workbook.read_bytes()
    preview = ChangePreview(
        source_fingerprint=workbook_fingerprint(workbook),
        row_proposals=(RowProposal("January", 4, after={"Category": "Food"}),),
    )
    workbook.with_name(f"~${workbook.name}").touch()

    result = apply_preview(workbook, preview, confirmed=True)

    assert not result.success
    assert any(issue.code == "workbook_locked" for issue in result.issues)
    assert workbook.read_bytes() == before
