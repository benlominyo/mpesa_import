"""Creation of the repository's blank finance ledger template."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table, TableStyleInfo


CATEGORIES = (
    "Income",
    "Food",
    "Transport",
    "Utilities",
    "Phone",
    "Personal",
    "Data",
    "Uncategorized",
)
MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
HEADERS = ("Month", "Date", "Description", "Category", "Income", "Expenses", "Balance")
TABLE_LAST_ROW = 203
VALIDATION_LAST_ROW = 1000


def _build_workbook() -> Workbook:
    workbook = Workbook()
    categories_sheet = workbook.active
    categories_sheet.title = "Categories"
    categories_sheet.sheet_state = "hidden"
    for row, category in enumerate(CATEGORIES, start=1):
        categories_sheet.cell(row=row, column=1, value=category)

    header_fill = PatternFill(fill_type="solid", fgColor="D9EAD3")
    category_validation_formula = "Categories!$A$1:$A$8"

    for month in MONTHS:
        sheet = workbook.create_sheet(month)
        sheet["A1"] = f"{month} Finance Ledger"

        for column, header in enumerate(HEADERS, start=1):
            cell = sheet.cell(row=3, column=column, value=header)
            cell.font = Font(bold=True)
            cell.fill = header_fill
            sheet.column_dimensions[cell.column_letter].width = 13

        for row in range(4, TABLE_LAST_ROW + 1):
            sheet.cell(row=row, column=7, value=f"=SUM($E$4:E{row})-SUM($F$4:F{row})")
            sheet.cell(row=row, column=2).number_format = "yyyy-mm-dd"
            for column in (5, 6, 7):
                sheet.cell(row=row, column=column).number_format = "0.00"

        table = Table(displayName=f"Ledger_{month}", ref=f"A3:G{TABLE_LAST_ROW}")
        table.tableStyleInfo = TableStyleInfo(
            name="TableStyleMedium2",
            showFirstColumn=False,
            showLastColumn=False,
            showRowStripes=True,
            showColumnStripes=False,
        )
        sheet.add_table(table)

        validation = DataValidation(
            type="list",
            formula1=category_validation_formula,
            allow_blank=True,
        )
        validation.error = "Choose a category from the workbook list"
        validation.errorTitle = "Invalid category"
        validation.prompt = "Select a category"
        validation.promptTitle = "Category"
        sheet.add_data_validation(validation)
        validation.add(f"D4:D{VALIDATION_LAST_ROW}")

        sheet.conditional_formatting.add(
            f"F4:F{TABLE_LAST_ROW}",
            CellIsRule(
                operator="greaterThan",
                formula=["400"],
                fill=PatternFill(fill_type="solid", fgColor="F4CCCC"),
            ),
        )

    workbook.active = 1
    return workbook


def create_finance_template(path: Path, *, replace_existing: bool = False) -> Path:
    """Create a blank template at ``path`` without silently replacing a file."""
    path = Path(path).expanduser()
    if path.suffix.lower() != ".xlsx":
        raise ValueError("output must be an .xlsx workbook path")
    if path.is_dir():
        raise IsADirectoryError(f"output is a directory: {path}")
    if path.is_symlink():
        raise ValueError("output must not be a symbolic link")
    if not path.parent.is_dir():
        raise FileNotFoundError(f"output directory does not exist: {path.parent}")
    if path.exists() and not replace_existing:
        raise FileExistsError(f"refusing to replace existing workbook: {path}")

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.stem}-",
        suffix=".tmp.xlsx",
        dir=path.parent,
    )
    os.close(descriptor)
    temporary_path = Path(temporary_name)
    workbook = _build_workbook()
    try:
        workbook.save(temporary_path)
        if path.exists() and not replace_existing:
            raise FileExistsError(f"refusing to replace existing workbook: {path}")
        os.replace(temporary_path, path)
    finally:
        workbook.close()
        temporary_path.unlink(missing_ok=True)

    return path
