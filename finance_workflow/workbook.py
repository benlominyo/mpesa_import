"""Read-only workbook snapshots and guarded workbook commit helpers."""

from __future__ import annotations

import hashlib
import math
import os
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook

from .locking import is_workbook_locked as _is_workbook_locked, writer_lock
from .models import LedgerTransaction, ValidationIssue, WorkbookSnapshot
from .schema import inspect_schema, period_for_transaction


def workbook_fingerprint(path: Path) -> str:
    path = Path(path)
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_snapshot(path: Path) -> WorkbookSnapshot:
    path = Path(path)
    if not path.exists():
        return WorkbookSnapshot(
            path=str(path),
            fingerprint_sha256="",
            issues=(ValidationIssue("missing_workbook", f"Workbook not found: {path}"),),
        )

    schema = inspect_schema(path)
    fingerprint = workbook_fingerprint(path)
    if schema.issues:
        return WorkbookSnapshot(
            path=str(path),
            fingerprint_sha256=fingerprint,
            month_sheets=schema.month_sheets,
            category_choices=schema.category_choices,
            formula_managed_cells=schema.formula_managed_cells,
            taxonomy_nodes=schema.taxonomy_nodes,
            merchants=schema.merchants,
            merchant_aliases=schema.merchant_aliases,
            transaction_labels=schema.transaction_labels,
            issues=schema.issues,
        )

    workbook = load_workbook(path, data_only=False)
    transactions: list[LedgerTransaction] = []
    issues: list[ValidationIssue] = list(schema.issues)

    try:
        for sheet_name in schema.month_sheets:
            sheet = workbook[sheet_name]
            header_row = schema.header_rows[sheet_name]
            column_numbers = {name: number for name, number in schema.required_columns.items()}
            tx_column = next((cell.column for cell in sheet[header_row] if str(cell.value or "").strip().casefold() in ("transaction id", "transaction_id")), None)
            receipt_column = next((cell.column for cell in sheet[header_row] if str(cell.value or "").strip().casefold() in ("receipt no", "receipt_no")), None)

            for source_row in range(header_row + 1, sheet.max_row + 1):
                values = {name: sheet.cell(source_row, column_numbers[name]).value for name in column_numbers}
                if not any(value is not None for value in values.values()):
                    continue

                description = str(values.get("Description") or "").strip()
                if not description:
                    # Keep summary/title markers in the Month column out of the
                    # transaction stream. Any other populated ledger field without
                    # a description remains malformed and blocks guarded writes.
                    meaningful_values = (
                        value for name, value in values.items()
                        if name != "Month" and not (isinstance(value, str) and value.startswith("="))
                    )
                    if any(value is not None for value in meaningful_values):
                        issues.append(ValidationIssue(
                            "missing_description",
                            "Ledger row has no description",
                            sheet=sheet_name,
                            coordinate=f"{sheet_name}!{source_row}",
                        ))
                    continue

                def amount(name: str) -> float | None:
                    value = values[name]
                    if value is None:
                        return None
                    if name == "Balance" and isinstance(value, str) and value.startswith("="):
                        # Balance is formula-managed in supported workbooks. Its
                        # cached result may be absent or stale, so it is not a
                        # transaction input for validation or reconciliation.
                        return None
                    try:
                        number = float(value) if isinstance(value, (int, float)) else float(str(value).replace(",", ""))
                    except ValueError:
                        number = None
                    if number is None or not math.isfinite(number):
                        issues.append(ValidationIssue(
                            "malformed_amount",
                            f"Ledger row has malformed {name}",
                            sheet=sheet_name,
                            coordinate=f"{sheet_name}!{column_numbers[name]}{source_row}",
                        ))
                        return None
                    return number

                month = str(values.get("Month") or "").strip() or None
                category = str(values.get("Category") or "").strip() or None
                if category is not None and category not in schema.category_choices:
                    issues.append(ValidationIssue(
                        "category_not_in_validation",
                        "Ledger category is absent from workbook vocabulary",
                        sheet=sheet_name,
                        coordinate=f"{sheet_name}!{column_numbers['Category']}{source_row}",
                    ))

                date_value = values.get("Date")
                if not isinstance(date_value, (date, datetime, str)) and date_value is not None:
                    date_value = str(date_value)

                period = period_for_transaction(sheet_name, date_value)
                if date_value is not None and period is None:
                    issues.append(ValidationIssue(
                        "wrong_year_destination" if "-" in sheet_name else "malformed_date",
                        "Ledger date does not match the source period sheet",
                        sheet=sheet_name,
                        coordinate=f"{sheet_name}!{column_numbers['Date']}{source_row}",
                    ))

                transaction_id = str(sheet.cell(source_row, tx_column).value).strip() if tx_column and sheet.cell(source_row, tx_column).value is not None else None
                receipt_value = sheet.cell(source_row, receipt_column).value if receipt_column else None
                receipt_number = str(receipt_value).strip() or None if receipt_value is not None else None

                if month:
                    month_matches = month.casefold() == sheet_name.casefold()
                    explicit_period = period_for_transaction(sheet_name, date_value)
                    if explicit_period and month.casefold() in (explicit_period, sheet_name.casefold(), explicit_period.split("-")[-1]):
                        month_matches = True
                    if not month_matches:
                        month_names = ("", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
                        if explicit_period:
                            month_number = int(explicit_period[-2:])
                            month_name = month_names[month_number]
                            if month.casefold() in (month_name.casefold(), month_name[:3].casefold(), f"{month_number:02d}"):
                                month_matches = True
                    if not month_matches:
                        issues.append(ValidationIssue(
                            "sheet_month_mismatch",
                            "Ledger Month does not match the source sheet",
                            sheet=sheet_name,
                            coordinate=f"{sheet_name}!{column_numbers['Month']}{source_row}",
                        ))

                transactions.append(LedgerTransaction(
                    month=month,
                    date=date_value,
                    description=description,
                    category=category,
                    income=amount("Income"),
                    expenses=amount("Expenses"),
                    balance=amount("Balance"),
                    source_sheet=sheet_name,
                    source_row=source_row,
                    period=period,
                    transaction_id=transaction_id,
                    receipt_number=receipt_number,
                ))
    finally:
        workbook.close()

    temporary_snapshot = WorkbookSnapshot(
        path=str(path),
        fingerprint_sha256=fingerprint,
        month_sheets=schema.month_sheets,
        transactions=tuple(transactions),
        category_choices=schema.category_choices,
        formula_managed_cells=schema.formula_managed_cells,
        taxonomy_nodes=schema.taxonomy_nodes,
        merchants=schema.merchants,
        merchant_aliases=schema.merchant_aliases,
        transaction_labels=schema.transaction_labels,
        issues=tuple(issues),
    )
    from .labels import validate_transaction_labels
    issues.extend(validate_transaction_labels(temporary_snapshot, schema.transaction_labels))

    return WorkbookSnapshot(
        path=str(path),
        fingerprint_sha256=fingerprint,
        month_sheets=schema.month_sheets,
        transactions=tuple(transactions),
        category_choices=schema.category_choices,
        formula_managed_cells=schema.formula_managed_cells,
        taxonomy_nodes=schema.taxonomy_nodes,
        merchants=schema.merchants,
        merchant_aliases=schema.merchant_aliases,
        transaction_labels=schema.transaction_labels,
        issues=tuple(issues),
    )


def is_workbook_locked(path: Path) -> bool:
    path = Path(path)
    spreadsheet_lock = path.with_name(f"~${path.name}")
    if spreadsheet_lock.exists():
        return True
    return _is_workbook_locked(path)
