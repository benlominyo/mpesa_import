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
