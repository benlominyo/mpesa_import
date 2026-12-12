"""Read-only workbook schema inspection."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

from openpyxl import load_workbook

from .models import ValidationIssue, WorkbookSchema


REQUIRED_COLUMNS = ("Month", "Date", "Description", "Category", "Income", "Expenses", "Balance")


def _normalized(value: object | None) -> str:
    return str(value).strip().lower() if value is not None else ""


def _find_header(sheet) -> tuple[int, dict[str, int]] | None:
    for row in sheet.iter_rows():
        columns: dict[str, int] = {}
        for cell in row:
            normalized = _normalized(cell.value)
            if normalized:
                for name in REQUIRED_COLUMNS:
                    if normalized == name.lower():
                        columns[name] = cell.column
        if set(columns) == set(REQUIRED_COLUMNS):
            return row[0].row, columns
    return None


def _read_formula_category_choices(workbook, formula: str) -> tuple[str, ...]:
    """Read a category validation list from a workbook sheet/range."""
    if "!" not in formula:
        return ()
    sheet_name, range_text = formula.split("!", 1)
    sheet_name = sheet_name.strip("'\"$")
    if sheet_name not in workbook.sheetnames:
        return ()

    sheet = workbook[sheet_name]
    range_text = range_text.strip("$").replace("$", "")
    try:
        start, end = range_text.split(":", 1)
        cells = sheet[start:end]
    except Exception:
        return ()

    values: list[str] = []
    for row in cells:
        for cell in row:
            if isinstance(cell.value, str) and cell.value.strip():
                values.append(cell.value.strip())
    return tuple(dict.fromkeys(values))


def inspect_schema(path: Path) -> WorkbookSchema:
    """Inspect a workbook without changing it or requiring a real ledger."""
    path = Path(path)
    issues: list[ValidationIssue] = []

    if not path.exists():
        issues.append(ValidationIssue("missing_workbook", f"Workbook not found: {path}"))
        return WorkbookSchema(path=str(path), issues=tuple(issues))

    try:
        workbook = load_workbook(path, data_only=False)
    except Exception as exc:
        issues.append(ValidationIssue("unreadable_workbook", f"Could not read workbook: {exc}"))
        return WorkbookSchema(path=str(path), issues=tuple(issues))

    month_sheets: list[str] = []
    header_rows: dict[str, int] = {}
    required_columns: dict[str, int] = {}
    formula_cells: list[str] = []
    validation_sources: list[str] = []
    category_choices: list[str] = []
    table_ranges: dict[str, str] = {}
    supported_features: set[str] = set()

    for sheet in workbook.worksheets:
        header = _find_header(sheet)
        if header is None:
            continue

        header_row, columns = header
        month_sheets.append(sheet.title)
        header_rows[sheet.title] = header_row
        if not required_columns:
            required_columns = dict(columns)
        elif set(required_columns) != set(columns):
            issues.append(
                ValidationIssue(
                    "ambiguous_ledger_columns",
                    f"Required columns differ in sheet {sheet.title}",
                    sheet=sheet.title,
                )
            )

        for row in sheet.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    formula_cells.append(f"{sheet.title}!{cell.coordinate}")

        if sheet.conditional_formatting:
            supported_features.add("conditional_formatting")
        if sheet.tables:
            supported_features.add("tables")
            for table in sheet.tables.values():
                table_ranges[sheet.title] = table.ref

        if sheet.iter_rows():
            for row in sheet.iter_rows():
                for cell in row:
                    if cell.has_style:
                        supported_features.add("styles")
                        break
                if "styles" in supported_features:
                    break

        for validation in sheet.data_validations.dataValidation:
            if validation.type == "list" and validation.formula1:
                source = validation.formula1
                validation_sources.append(source)
                choices = _read_formula_category_choices(workbook, source)
                category_choices.extend(choices)
                supported_features.add("category_validation")

        if any(isinstance(value, str) and value.startswith("=") for row in sheet.iter_rows() for value in (cell.value for cell in row)):
            supported_features.add("formulas")

    if not month_sheets:
        issues.append(
            ValidationIssue(
                "unknown_ledger_schema",
                "No worksheet contains the required ledger column header",
            )
        )

    return WorkbookSchema(
        path=str(path),
        month_sheets=tuple(month_sheets),
        required_columns=required_columns,
        header_rows=header_rows,
        category_choices=tuple(dict.fromkeys(category_choices)),
        category_validation_sources=tuple(dict.fromkeys(validation_sources)),
        formula_managed_cells=tuple(formula_cells),
        supported_features=tuple(sorted(supported_features)),
        table_ranges=table_ranges,
        issues=tuple(issues),
    )
