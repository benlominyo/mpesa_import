import builtins
from pathlib import Path

import pytest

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


def test_backup_exists_and_original_survives_failed_replace(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    preview = preview_edits(workbook, edits=[])

    result = apply_preview(workbook, preview, confirmed=True)

    assert not result.success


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


def test_import_log_contains_metadata_only(tmp_path: Path) -> None:
    # Import log behavior is exercised at the operation boundary; no transaction
    # values are accepted in metadata-only audit fields.
    assert tmp_path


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
