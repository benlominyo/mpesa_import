import json
import shutil
from contextlib import contextmanager

from openpyxl import load_workbook

from finance_workflow import guarded_write as guarded_write_module
from finance_workflow.guarded_write import WORKBOOK_LOCKED_MESSAGE, append_table_rows, guarded_workbook_write
from finance_workflow.models import ValidationIssue
from finance_workflow.workbook import read_snapshot, workbook_fingerprint
from tests.fixtures.workbooks import create_supported_workbook


def _copy(source, temp):
    shutil.copy2(source, temp)


def test_guarded_write_rejects_stale_fingerprint(tmp_path):
    wb = create_supported_workbook(tmp_path / "w.xlsx")
    result = guarded_workbook_write(wb, "0" * 64, write=_copy, verify=lambda snap: [], audit={})
    assert not result.success and result.issues[0].code == "stale_fingerprint"


def test_guarded_write_keeps_original_when_verify_fails(tmp_path):
    wb = create_supported_workbook(tmp_path / "w.xlsx")
    before = workbook_fingerprint(wb)
    fp = read_snapshot(wb).fingerprint_sha256
    result = guarded_workbook_write(
        wb, fp, write=_copy, verify=lambda snap: [ValidationIssue("x", "x")], audit={}
    )
    assert not result.success and workbook_fingerprint(wb) == before
    assert [issue.code for issue in result.issues] == ["x"]
    assert result.backup_path
    assert not list(wb.parent.glob(".finance-preview-*"))


def test_guarded_write_replaces_and_backs_up(tmp_path):
    wb = create_supported_workbook(tmp_path / "workbooks" / "w.xlsx")
    fp = read_snapshot(wb).fingerprint_sha256

    def write(source, temp):
        book = load_workbook(source)
        try:
            append_table_rows(
                book, "Taxonomy", "TaxonomyTable",
                ("Label ID", "Dimension", "Display Name", "Parent ID", "Active"),
                [{"Label ID": "purpose-new", "Dimension": "purpose", "Display Name": "New",
                  "Parent ID": None, "Active": True}],
            )
            book.save(temp)
        finally:
            book.close()

    result = guarded_workbook_write(wb, fp, write=write, verify=lambda snap: [], audit={"row_count": 0})
    assert result.success, result
    assert list((tmp_path / "workbooks" / "backups" / "w").glob("*.xlsx"))
    assert any(n.label_id == "purpose-new" for n in read_snapshot(wb).taxonomy_nodes)
    lines = (tmp_path / "local-data" / "import-log.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["row_count"] == 0 and record["result"] == "success" and record["timestamp"]


def test_excel_lock_file_found_inside_the_writer_lock_blocks_the_write(tmp_path):
    # The caller's pre-check is skipped: the ~$ file exists only when guarded_workbook_write runs.
    wb = create_supported_workbook(tmp_path / "w.xlsx")
    before = wb.read_bytes()
    fp = read_snapshot(wb).fingerprint_sha256
    wb.with_name(f"~${wb.name}").touch()
    calls = []

    result = guarded_workbook_write(wb, fp, write=lambda s, t: calls.append(1), verify=lambda snap: [], audit={})

    assert not result.success and calls == []
    assert [(i.code, i.message) for i in result.issues] == [("workbook_locked", WORKBOOK_LOCKED_MESSAGE)]
    assert wb.read_bytes() == before


def test_writer_lock_held_elsewhere_reports_workbook_locked(tmp_path, monkeypatch):
    wb = create_supported_workbook(tmp_path / "w.xlsx")
    before = wb.read_bytes()
    fp = read_snapshot(wb).fingerprint_sha256

    @contextmanager
    def busy(_path):
        raise BlockingIOError("Workbook is already locked by another writer: /private/path")
        yield

    monkeypatch.setattr(guarded_write_module, "writer_lock", busy)
    result = guarded_workbook_write(wb, fp, write=_copy, verify=lambda snap: [], audit={})

    assert not result.success
    assert [(i.code, i.message) for i in result.issues] == [("workbook_locked", WORKBOOK_LOCKED_MESSAGE)]
    assert "/private/path" not in result.message
    assert wb.read_bytes() == before


def test_shared_lock_message_text():
    assert WORKBOOK_LOCKED_MESSAGE == (
        "The workbook is open in Excel or another program. Close it, then try again. "
        "If Excel is closed, delete the leftover ~$ lock file next to the workbook."
    )
