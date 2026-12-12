"""Read-only workbook snapshots and guarded workbook commit helpers."""

from __future__ import annotations

import hashlib
import os
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Iterator

from openpyxl import load_workbook

from .models import LedgerTransaction, ValidationIssue, WorkbookSnapshot
from .schema import inspect_schema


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
            issues=schema.issues,
        )

    workbook = load_workbook(path, data_only=False)
    transactions: list[LedgerTransaction] = []
    issues: list[ValidationIssue] = list(schema.issues)

    for sheet_name in schema.month_sheets:
        sheet = workbook[sheet_name]
        header_row = schema.header_rows[sheet_name]
        column_numbers = {name: number for name, number in schema.required_columns.items()}

        for source_row in range(header_row + 1, sheet.max_row + 1):
            values = {name: sheet.cell(source_row, column_numbers[name]).value for name in column_numbers}
            if not any(value is not None for value in values.values()):
                continue

            description = str(values.get("Description") or "").strip()
            if not description:
                if any(values.values()):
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
                if isinstance(value, (int, float)):
                    return float(value)
                try:
                    return float(str(value).replace(",", ""))
                except ValueError:
                    issues.append(ValidationIssue(
                        "malformed_amount",
                        f"Ledger row has malformed {name}",
                        sheet=sheet_name,
                        coordinate=f"{sheet_name}!{column_numbers[name]}{source_row}",
                    ))
                    return None

            month = str(values.get("Month") or "").strip() or None
            date_value = values.get("Date")
            if not isinstance(date_value, (date, datetime, str)) and date_value is not None:
                date_value = str(date_value)
            category = str(values.get("Category") or "").strip() or None
            if category is not None and category not in schema.category_choices:
                issues.append(ValidationIssue(
                    "category_not_in_validation",
                    "Ledger category is absent from workbook vocabulary",
                    sheet=sheet_name,
                    coordinate=f"{sheet_name}!{column_numbers['Category']}{source_row}",
                ))

            if month and month.casefold() != sheet_name.casefold():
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
            ))

    workbook.close()
    return WorkbookSnapshot(
        path=str(path),
        fingerprint_sha256=fingerprint,
        month_sheets=schema.month_sheets,
        transactions=tuple(transactions),
        category_choices=schema.category_choices,
        formula_managed_cells=schema.formula_managed_cells,
        issues=tuple(issues),
    )


@contextmanager
def writer_lock(path: Path) -> Iterator[None]:
    """Acquire a local cross-process lock for guarded workbook writes."""
    import fcntl

    path = Path(path)
    lock_path = path.with_name(f".{path.name}.finance.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a+")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


def is_workbook_locked(path: Path) -> bool:
    path = Path(path)
    lock_path = path.with_name(f".{path.name}.finance.lock")

    if lock_path.exists():
        try:
            import fcntl
            with lock_path.open("a+") as handle:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except BlockingIOError:
            return True

    spreadsheet_lock = path.with_name(f"~${path.name}")
    if spreadsheet_lock.exists():
        return True

    try:
        import fcntl
        if not path.exists():
            return False
        with path.open("rb") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        return False
    except BlockingIOError:
        return True
