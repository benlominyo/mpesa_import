"""Ledger fact edits (date, description, amounts) through the guarded label-change writer."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from openpyxl import load_workbook

from finance_workflow.guarded_write import append_table_rows
from finance_workflow.label_changes import (
    FieldEdit,
    LabelChange,
    LabelChangeSet,
    apply_label_changes,
    check_label_changes,
)
from finance_workflow.taxonomy import taxonomy_fingerprint
from finance_workflow.taxonomy_additions import TaxonomyAdditions
from finance_workflow.workbook import read_snapshot, workbook_fingerprint
from tests.fixtures.workbooks import create_supported_workbook

TAX = ("Label ID", "Dimension", "Display Name", "Parent ID", "Active")
MER = ("Merchant ID", "Display Name", "Active")


def _workbook(tmp_path: Path, *, legacy_row: bool = False) -> Path:
    path = create_supported_workbook(tmp_path / "w.xlsx")
    book = load_workbook(path)
    append_table_rows(book, "Taxonomy", "TaxonomyTable", TAX, [dict(zip(TAX, row)) for row in (
        ("food", "purpose", "Food", None, True),
    )])
    append_table_rows(book, "Merchants", "MerchantsTable", MER, [dict(zip(MER, ("m1", "M1", True)))])
    if legacy_row:
        book["January"].cell(5, 8).value = None  # groceries row loses its Transaction ID
    book.save(path)
    return path


def _set(path: Path, *, edits=(), changes=()) -> LabelChangeSet:
    snap = read_snapshot(path)
    return LabelChangeSet(
        snap.fingerprint_sha256,
        taxonomy_fingerprint(snap.taxonomy_nodes, snap.merchant_aliases),
        TaxonomyAdditions(),
        tuple(changes),
        field_edits=tuple(edits),
    )


def _row(path: Path, sheet: str, row: int):
    return next(t for t in read_snapshot(path).transactions if t.source_sheet == sheet and t.source_row == row)


def _codes(issues) -> list[str]:
    return [issue.code for issue in issues]


GROCERIES = dict(transaction_id="tx-jan-groceries", date=date(2026, 1, 6),
                 description="Synthetic groceries", income_minor=None, expense_minor=12500)


def _edit(**overrides) -> FieldEdit:
    return FieldEdit(**{**GROCERIES, **overrides})


def test_edit_description_and_amount_applies_to_that_row_only(tmp_path):
    path = _workbook(tmp_path)
    before = {(t.source_sheet, t.source_row): t for t in read_snapshot(path).transactions}
    result = apply_label_changes(path, _set(path, edits=[_edit(description="Synthetic market", expense_minor=1250)]),
                                 confirmed=True)
    assert result.success, result.issues
    after = {(t.source_sheet, t.source_row): t for t in read_snapshot(path).transactions}
    edited = after[("January", 5)]
    assert edited.description == "Synthetic market"
    assert edited.expenses == 12.5
    for key, row in before.items():
        if key != ("January", 5):
            assert (after[key].date, after[key].description, after[key].income, after[key].expenses) == (
                row.date, row.description, row.income, row.expenses)
    sheet = load_workbook(path)["January"]
    assert str(sheet.cell(5, 7).value).startswith("=")
    assert str(sheet.cell(4, 7).value).startswith("=")


def test_edit_legacy_row_by_sheet_row_key(tmp_path):
    path = _workbook(tmp_path, legacy_row=True)
    result = apply_label_changes(
        path, _set(path, edits=[_edit(transaction_id="January:5", description="Synthetic legacy")]), confirmed=True)
    assert result.success, result.issues
    assert _row(path, "January", 5).description == "Synthetic legacy"
    assert _row(path, "January", 4).description == "Synthetic salary"


def test_date_outside_sheet_period_rejected(tmp_path):
    path = _workbook(tmp_path)
    fingerprint = workbook_fingerprint(path)
    change = _set(path, edits=[_edit(date=date(2026, 2, 6))])
    assert _codes(check_label_changes(path, change)) == ["date_outside_sheet_period"]
    assert not apply_label_changes(path, change, confirmed=True).success
    assert workbook_fingerprint(path) == fingerprint


def test_date_within_period_is_written(tmp_path):
    path = _workbook(tmp_path)
    assert apply_label_changes(path, _set(path, edits=[_edit(date=date(2026, 1, 20))]), confirmed=True).success
    assert _row(path, "January", 5).period == "2026-01"
    assert str(_row(path, "January", 5).date)[:10] == "2026-01-20"


@pytest.mark.parametrize("text", ["", "   ", "=1+1", "a\x00b", "x" * 1001])
def test_invalid_description_rejected(tmp_path, text):
    path = _workbook(tmp_path)
    assert _codes(check_label_changes(path, _set(path, edits=[_edit(description=text)]))) == ["invalid_description"]


def test_description_is_trimmed(tmp_path):
    path = _workbook(tmp_path)
    assert apply_label_changes(path, _set(path, edits=[_edit(description="  Synthetic shop  ")]), confirmed=True).success
    assert _row(path, "January", 5).description == "Synthetic shop"


@pytest.mark.parametrize("income,expense", [(-1, None), (None, None), (10**12 + 1, None), (None, -5)])
def test_invalid_amount_rejected(tmp_path, income, expense):
    path = _workbook(tmp_path)
    issues = check_label_changes(path, _set(path, edits=[_edit(income_minor=income, expense_minor=expense)]))
    assert _codes(issues) == ["invalid_amount"]


def test_no_field_change_and_duplicate(tmp_path):
    path = _workbook(tmp_path)
    assert _codes(check_label_changes(path, _set(path, edits=[_edit()]))) == ["no_field_change"]
    twice = [_edit(description="A"), _edit(description="B")]
    assert "duplicate_change" in _codes(check_label_changes(path, _set(path, edits=twice)))


def test_unknown_row_rejected(tmp_path):
    path = _workbook(tmp_path)
    assert _codes(check_label_changes(path, _set(path, edits=[_edit(transaction_id="January:99")]))) == [
        "unknown_transaction"]


def test_description_edit_plus_merchant_conflicts(tmp_path):
    path = _workbook(tmp_path)
    change = _set(path, edits=[_edit(description="Synthetic market")],
                  changes=[LabelChange("tx-jan-groceries", "food", None, (), "m1")])
    assert "edit_conflict" in _codes(check_label_changes(path, change))


def test_field_edit_and_label_change_in_one_write(tmp_path):
    path = _workbook(tmp_path)
    change = _set(path, edits=[_edit(expense_minor=9900)],
                  changes=[LabelChange("tx-jan-groceries", "food", None, (), None)])
    assert apply_label_changes(path, change, confirmed=True).success
    snap = read_snapshot(path)
    assert _row(path, "January", 5).expenses == 99.0
    assert [(l.transaction_id, l.label_id) for l in snap.transaction_labels] == [("tx-jan-groceries", "food")]


def test_check_writes_nothing(tmp_path):
    path = _workbook(tmp_path)
    fingerprint = workbook_fingerprint(path)
    assert check_label_changes(path, _set(path, edits=[_edit(description="Synthetic market")])) == ()
    assert workbook_fingerprint(path) == fingerprint


def test_date_edit_shows_a_date_not_a_time_in_excel(tmp_path):
    path = _workbook(tmp_path)
    assert apply_label_changes(path, _set(path, edits=[_edit(date=date(2026, 1, 20))]), confirmed=True).success
    cell = load_workbook(path)["January"].cell(5, 2)
    assert cell.is_date
    assert "h" not in cell.number_format.lower()
