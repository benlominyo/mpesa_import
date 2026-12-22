import shutil

from openpyxl import load_workbook

from finance_workflow.guarded_write import append_table_rows, guarded_workbook_write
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
    assert not list(wb.parent.glob(".finance-preview-*"))


def test_guarded_write_replaces_and_backs_up(tmp_path):
    wb = create_supported_workbook(tmp_path / "w.xlsx")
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
    assert list((tmp_path / "backups" / "w").glob("*.xlsx"))
    assert any(n.label_id == "purpose-new" for n in read_snapshot(wb).taxonomy_nodes)
