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
        sheet.append([*VISIBLE_COLUMNS, "Transaction ID"])

        header_row = 3
        if sheet_name == "January":
            rows = [
                ["January", "2026-01-05", "Synthetic salary", "Income", 1000.0, None, None, "tx-jan-salary"],
                ["January", "2026-01-06", "Synthetic groceries", "Food", None, 125.0, None, "tx-jan-groceries"],
            ]
        else:
            rows = [
                ["February", "2026-02-02", "Synthetic rent", "Utilities", None, 500.0, None, "tx-feb-rent"],
            ]

        for offset, row in enumerate(rows, start=1):
            sheet.append(row)
            excel_row = header_row + offset
            sheet.cell(excel_row, 7, f"=SUM($E$4:E{excel_row})-SUM($F$4:F{excel_row})")

        last_row = header_row + len(rows)
        table = Table(displayName=f"Ledger_{sheet_name}", ref=f"A3:H{last_row}")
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

    for sheet_name, headers, table_name in (
        ("Taxonomy", ["Label ID", "Dimension", "Display Name", "Parent ID", "Active"], "TaxonomyTable"),
        ("Merchants", ["Merchant ID", "Display Name", "Active"], "MerchantsTable"),
        ("Merchant Aliases", ["Alias ID", "Merchant ID", "Normalized Pattern", "Match Type", "Active"], "MerchantAliasesTable"),
        ("Transaction Labels", ["Transaction ID", "Dimension", "Label ID", "Assignment Method", "Review Status"], "TransactionLabelsTable"),
        ("Monthly Analysis", ["Period", "Income", "Expenses", "Net", "Unknown Purpose Expense", "Purpose Coverage", "Notes"], "MonthlyAnalysisTable"),
    ):
        sheet = workbook.create_sheet(sheet_name)
        sheet.append(headers)
        end_column = chr(ord("A") + len(headers) - 1)
        table = Table(displayName=table_name, ref=f"A1:{end_column}1")
        table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
        sheet.add_table(table)

    workbook.save(path)
    return path


def create_period_alias_workbook(path: Path) -> Path:
    """Create synthetic year-qualified sheets using the Date header alias."""
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    workbook.remove(workbook.active)

    for sheet_name, date_value, description in (
        ("2026-01", "01/05/26", "Synthetic January"),
        ("2026-02", "02/02/26", "Synthetic February"),
    ):
        sheet = workbook.create_sheet(sheet_name)
        sheet.append(["Month", "Date (MM,DD,YY)", "Description", "Category", "Income", "Expenses", "Balance", "Transaction ID"])
        sheet.append([sheet_name, date_value, description, "Synthetic", 10.0, None, 10.0, f"tx-{sheet_name}"])

    taxonomy = workbook.create_sheet("Taxonomy")
    taxonomy.append(["Label ID", "Dimension", "Display Name", "Parent ID", "Active"])
    taxonomy.append(["purpose_test", "purpose", "Synthetic Purpose", None, True])

    merchants = workbook.create_sheet("Merchants")
    merchants.append(["Merchant ID", "Display Name", "Active"])
    merchants.append(["merchant_test", "Synthetic Merchant", True])

    aliases = workbook.create_sheet("Merchant Aliases")
    aliases.append(["Alias ID", "Merchant ID", "Normalized Pattern", "Match Type", "Active"])
    aliases.append(["alias_test", "merchant_test", "synthetic", "prefix", True])

    labels = workbook.create_sheet("Transaction Labels")
    labels.append(["Transaction ID", "Dimension", "Label ID", "Assignment Method", "Review Status"])
    labels.append(["tx-2026-01", "purpose", "purpose_test", "manual", "owner-approved"])

    workbook.save(path)
    return path


def create_migration_workbook(path: Path) -> Path:
    """Create synthetic repeated legacy categories for reversible migration tests."""
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    categories = workbook.active
    categories.title = "Categories"
    categories.sheet_state = "hidden"
    for index, category in enumerate(CATEGORIES, start=1):
        categories.cell(index, 1, category)

    sheet = workbook.create_sheet("January")
    sheet.append(["Synthetic Ledger"])
    sheet.append([])
    sheet.append([*VISIBLE_COLUMNS, "Transaction ID"])
    rows = (
        ["January", "2026-01-05", "Synthetic Repeat Shop", "Food", None, 20.0, None, "tx-repeat-1"],
        ["January", "2026-01-06", "Synthetic Repeat Shop", "Food", None, 30.0, None, "tx-repeat-2"],
        ["January", "2026-01-07", "Synthetic Conflict Shop", "Food", None, 40.0, None, "tx-conflict-1"],
        ["January", "2026-01-08", "Synthetic Conflict Shop", "Transport", None, 50.0, None, "tx-conflict-2"],
    )
    for offset, row in enumerate(rows, start=1):
        sheet.append(row)
        excel_row = 3 + offset
        sheet.cell(excel_row, 7, f"=SUM($E$4:E{excel_row})-SUM($F$4:F{excel_row})")
    table = Table(displayName="Ledger_January", ref="A3:H7")
    table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
    sheet.add_table(table)

    workbook.save(path)
    return path


def create_wrong_year_workbook(path: Path) -> Path:
    """Create a synthetic explicit-period sheet with a conflicting date year."""
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "2026-01"
    sheet.append(["Month", "Date", "Description", "Category", "Income", "Expenses", "Balance"])
    sheet.append(["2026-01", "2025-01-05", "Synthetic mismatch", None, 10.0, None, None])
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
