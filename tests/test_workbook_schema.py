from pathlib import Path

import pytest

from finance_workflow.schema import inspect_schema
from tests.fixtures.workbooks import (
    CATEGORIES,
    VISIBLE_COLUMNS,
    create_supported_workbook,
    create_period_alias_workbook,
    create_unknown_schema_workbook,
)


def test_inspect_schema_lists_month_sheets_and_columns(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "synthetic.xlsx")
    schema = inspect_schema(workbook)

    assert set(schema.month_sheets) == {"January", "February"}
    assert set(schema.required_columns) == set(VISIBLE_COLUMNS)
    assert not schema.issues


def test_inspect_schema_reads_category_validation_values(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "synthetic.xlsx")
    schema = inspect_schema(workbook)

    assert set(schema.category_choices) == set(CATEGORIES)
    assert "Categories!$A$1:$A$5" in schema.category_validation_sources


def test_inspect_schema_marks_formula_managed_cells(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "synthetic.xlsx")
    schema = inspect_schema(workbook)

    assert "January!G4" in schema.formula_managed_cells
    assert "February!G4" in schema.formula_managed_cells


def test_rejects_unknown_ledger_schema(tmp_path: Path) -> None:
    workbook = create_unknown_schema_workbook(tmp_path / "unknown.xlsx")
    schema = inspect_schema(workbook)

    assert not schema.month_sheets
    assert schema.issues
    assert any(issue.code == "unknown_ledger_schema" for issue in schema.issues)


def test_fixture_contains_supported_features(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "synthetic.xlsx")
    schema = inspect_schema(workbook)

    assert "formulas" in schema.supported_features
    assert "category_validation" in schema.supported_features
    assert "conditional_formatting" in schema.supported_features
    assert "styles" in schema.supported_features
    assert "tables" in schema.supported_features


def test_inspect_schema_date_aliases(tmp_path: Path) -> None:
    workbook = create_period_alias_workbook(tmp_path / "synthetic.xlsx")
    schema = inspect_schema(workbook)

    assert set(schema.month_sheets) == {"2026-01", "2026-02"}
    assert "January" not in schema.month_sheets
    assert "February" not in schema.month_sheets
    assert not schema.issues


def test_inspect_schema_year_qualified_period_sheets(tmp_path: Path) -> None:
    workbook = create_period_alias_workbook(tmp_path / "synthetic.xlsx")
    schema = inspect_schema(workbook)

    assert set(schema.month_sheets) == {"2026-01", "2026-02"}
    assert "January" not in schema.month_sheets
    assert "February" not in schema.month_sheets
    assert not schema.issues


def test_inspect_schema_supports_date_alias_and_period_sheets(tmp_path: Path) -> None:
    workbook = create_period_alias_workbook(tmp_path / "period_alias.xlsx")
    schema = inspect_schema(workbook)

    assert set(schema.month_sheets) == {"2026-01", "2026-02"}
    assert set(schema.required_columns) == set(VISIBLE_COLUMNS)
    assert len(schema.taxonomy_nodes) == 1
    assert len(schema.merchant_aliases) == 1
    assert not schema.issues


import math
import time

from openpyxl import Workbook, load_workbook

from finance_workflow import workbook as workbook_module
from finance_workflow.workbook import read_snapshot


@pytest.mark.parametrize("text", ["nan", "inf", "-Infinity"])
def test_non_finite_amount_text_is_malformed(tmp_path: Path, text: str) -> None:
    wb = create_supported_workbook(tmp_path / "finance.xlsx")
    book = load_workbook(wb)
    book["January"]["F5"] = text
    book.save(wb)

    snap = read_snapshot(wb)

    assert "malformed_amount" in {issue.code for issue in snap.issues}
    assert all(t.expenses is None or math.isfinite(t.expenses) for t in snap.transactions)


def _ledger_with_rows(path: Path, rows: int) -> Path:
    wb = create_supported_workbook(path)
    book = load_workbook(wb)
    sheet = book["January"]
    for index in range(rows):
        sheet.append(["January", "2026-01-05", f"Synthetic {index}", "Food", None, 1.0, None, f"tx-bulk-{index}"])
    book.save(wb)
    return wb


def _best_read_seconds(workbook: Path, runs: int = 3) -> float:
    timings = []
    for _ in range(runs):
        started = time.perf_counter()
        read_snapshot(workbook)
        timings.append(time.perf_counter() - started)
    return min(timings)


def test_snapshot_read_time_scales_linearly(tmp_path: Path) -> None:
    # A ratio, not a fixed limit: machine load slows both reads alike.
    # 4x the rows: linear reads give about 4, quadratic (the old per-row header lookup) about 16.
    # The wide gap keeps shared CI runners' timing noise from failing a linear read.
    small = _best_read_seconds(_ledger_with_rows(tmp_path / "small.xlsx", 1000))
    large = _best_read_seconds(_ledger_with_rows(tmp_path / "large.xlsx", 4000))

    assert large / small < 8.0

def test_workbook_is_closed_when_row_parsing_raises(tmp_path: Path, monkeypatch) -> None:
    wb = create_supported_workbook(tmp_path / "finance.xlsx")
    opened: list[int] = []
    closed: list[int] = []
    real_load = workbook_module.load_workbook
    real_close = Workbook.close

    def recording_load(path, **kwargs):
        book = real_load(path, **kwargs)
        opened.append(id(book))
        return book

    def spy_close(self):
        closed.append(id(self))
        return real_close(self)

    def boom(*args, **kwargs):
        raise RuntimeError("synthetic parse failure")

    monkeypatch.setattr(workbook_module, "load_workbook", recording_load)
    monkeypatch.setattr(Workbook, "close", spy_close)
    monkeypatch.setattr(workbook_module, "period_for_transaction", boom)

    with pytest.raises(RuntimeError, match="synthetic parse failure"):
        read_snapshot(wb)
    assert opened and opened[-1] in closed


from datetime import date as _date, datetime as _datetime

from finance_workflow.schema import period_for_transaction


def test_parse_ledger_date_agrees_with_period() -> None:
    from finance_workflow.schema import parse_ledger_date

    assert parse_ledger_date("03/04/26") == _date(2026, 3, 4)
    assert period_for_transaction("2026-03", "03/04/26") == "2026-03"
    assert parse_ledger_date("2026-01-05") == _date(2026, 1, 5)
    assert parse_ledger_date(_datetime(2026, 1, 5, 9, 0)) == _date(2026, 1, 5)
    assert parse_ledger_date(_date(2026, 1, 5)) == _date(2026, 1, 5)
    assert parse_ledger_date("not a date") is None
    assert parse_ledger_date(None) is None
