"""Synthetic workbook fixtures for finance-workflow tests."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table, TableStyleInfo


VISIBLE_COLUMNS = ["Month", "Date", "Description", "Category", "Income", "Expenses", "Balance"]
CATEGORIES = ["Income", "Food", "Transport", "Utilities", "Uncategorized"]


def create_supported_workbook(path: Path) -> Path:
    """Create a synthetic workbook with supported ledger features."""
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    categories = workbook.active
    categories.title = "Categories"
    categories.sheet_state = "hidden"
    for index, category in enumerate(CATEGORIES, start=1):
        categories.cell(row=index, column=1, value=category)

    for sheet_name in ("January", "February"):
        sheet = workbook.create_sheet(sheet_name)
        sheet.append(["Synthetic Ledger"])
        sheet.append([])
        sheet.append(VISIBLE_COLUMNS)

        header_row = 3
        if sheet_name == "January":
            rows = [
                ["January", "2026-01-05", "Synthetic salary", "Income", 1000.0, None, None],
                ["January", "2026-01-06", "Synthetic groceries", "Food", None, 125.0, None],
            ]
        else:
            rows = [
                ["February", "2026-02-02", "Synthetic rent", "Utilities", None, 500.0, None],
            ]

        for offset, row in enumerate(rows, start=1):
            sheet.append(row)
            excel_row = header_row + offset
            sheet.cell(excel_row, 7, f"=SUM($E$4:E{excel_row})-SUM($F$4:F{excel_row})")

        last_row = header_row + len(rows)
        table = Table(displayName=f"Ledger_{sheet_name}", ref=f"A3:G{last_row}")
        table.tableStyleInfo = TableStyleInfo(
            name="TableStyleMedium2", showRowStripes=True, showColumnStripes=False
        )
        sheet.add_table(table)

        for cell in sheet[header_row]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", fgColor="D9EAD3")

        validation = DataValidation(
            type="list", formula1="Categories!$A$1:$A$5", allow_blank=True
        )
        validation.error = "Choose a category from the workbook list"
        validation.errorTitle = "Invalid category"
        validation.prompt = "Select a category"
        validation.promptTitle = "Category"
        sheet.add_data_validation(validation)
        validation.add(f"D4:D{max(last_row, 100)}")

        for row in range(4, last_row + 1):
            sheet.cell(row, 5).number_format = '0.00'
            sheet.cell(row, 6).number_format = '0.00'
            sheet.cell(row, 7).number_format = '0.00'

        sheet.conditional_formatting.add(
            f"F4:F{last_row}",
            CellIsRule(operator="greaterThan", formula=["400"], fill=PatternFill("solid", fgColor="F4CCCC")),
        )

        sheet["A100"] = "Synthetic summary row"

    workbook.save(path)
    return path


def create_unknown_schema_workbook(path: Path) -> Path:
    """Create a workbook whose ledger header cannot be recognized."""
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Notes"
    sheet.append(["Book", "Day", "Text", "Amount"])
    workbook.save(path)
    return path
