"""Shared guarded workbook write: lock, fingerprint, backup, temp copy, validation, atomic swap, audit."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Callable, Mapping, Sequence

from openpyxl.utils.cell import get_column_letter, range_boundaries

from .models import ApplyResult, ValidationIssue, WorkbookSnapshot
from .workbook import read_snapshot, workbook_fingerprint, writer_lock

WORKBOOK_LOCKED_MESSAGE = (
    "The workbook is open in Excel or another program. Close it, then try again. "
    "If Excel is closed, delete the leftover ~$ lock file next to the workbook."
)


def _locked_result() -> ApplyResult:
    return ApplyResult(False, "Workbook is locked", (ValidationIssue("workbook_locked", WORKBOOK_LOCKED_MESSAGE),))


def append_table_rows(
    workbook,
    sheet_name: str,
    table_name: str,
    headers: Sequence[str],
    rows: Sequence[Mapping[str, object]],
) -> None:
    if not rows:
        return
    if sheet_name not in workbook.sheetnames or table_name not in workbook[sheet_name].tables:
        raise ValueError("Required classification table is unavailable")
    sheet = workbook[sheet_name]
    table = sheet.tables[table_name]
    min_col, header_row, max_col, table_end_row = range_boundaries(table.ref)
    expected_headers = tuple(headers)
    actual_headers = tuple(sheet.cell(header_row, column).value for column in range(min_col, max_col + 1))
    if actual_headers != expected_headers or len(actual_headers) != len(expected_headers):
        raise ValueError("Classification table headers do not match the supported schema")

    used_columns = max(sheet.max_column, max_col)
    # An emptied table holds one blank row (see replace_table_rows): fill it instead of leaving a gap.
    only_blank_row = table_end_row == header_row + 1 and all(
        sheet.cell(table_end_row, column).value is None for column in range(1, used_columns + 1)
    )
    first_row = table_end_row if only_blank_row else table_end_row + 1
    last_row = first_row + len(rows) - 1
    if any(
        sheet.cell(row_index, column).value is not None
        for row_index in range(first_row, last_row + 1)
        for column in range(1, used_columns + 1)
    ):
        raise ValueError("Classification table cannot be safely extended")

    for row_index, record in enumerate(rows, start=first_row):
        for column, header in enumerate(expected_headers, start=min_col):
            sheet.cell(row_index, column).value = record[header]
    table.ref = (
        f"{get_column_letter(min_col)}{header_row}:"
        f"{get_column_letter(max_col)}{last_row}"
    )


def replace_table_rows(
    workbook,
    sheet_name: str,
    table_name: str,
    headers: Sequence[str],
    *,
    drop: Callable[[tuple[object, ...]], bool],
    new_rows: Sequence[Mapping[str, object]] = (),
) -> None:
    """Remove the body rows that drop() picks, keep the rest in order, append new_rows, and resize the table."""
    if sheet_name not in workbook.sheetnames or table_name not in workbook[sheet_name].tables:
        raise ValueError("Required classification table is unavailable")
    sheet = workbook[sheet_name]
    table = sheet.tables[table_name]
    min_col, header_row, max_col, end_row = range_boundaries(table.ref)
    columns = range(min_col, max_col + 1)
    if tuple(sheet.cell(header_row, column).value for column in columns) != tuple(headers):
        raise ValueError("Classification table headers do not match the supported schema")

    body = [
        tuple(sheet.cell(row, column).value for column in columns)
        for row in range(header_row + 1, end_row + 1)
    ]
    new_body = [values for values in body if any(value is not None for value in values) and not drop(values)]
    new_body += [tuple(record[header] for header in headers) for record in new_rows]
    new_end = header_row + len(new_body)

    used_columns = max(sheet.max_column, max_col)
    if any(
        sheet.cell(row, column).value is not None
        for row in range(end_row + 1, new_end + 1)
        for column in range(1, used_columns + 1)
    ):
        raise ValueError("Classification table cannot be safely extended")

    for row, values in enumerate(new_body, start=header_row + 1):
        for column, value in zip(columns, values):
            sheet.cell(row, column).value = value
    for row in range(new_end + 1, end_row + 1):
        for column in columns:
            sheet.cell(row, column).value = None
    # Excel calls a table without a data row corrupt, so an empty body keeps one blank row.
    table.ref = f"{get_column_letter(min_col)}{header_row}:{get_column_letter(max_col)}{max(new_end, header_row + 1)}"


def guarded_workbook_write(
    workbook_path: Path,
    source_fingerprint: str,
    *,
    write: Callable[[Path, Path], None],
    verify: Callable[[WorkbookSnapshot], list[ValidationIssue]],
    audit: Mapping[str, object],
) -> ApplyResult:
    """write(source, temp) saves the changed workbook to temp; verify(snapshot) returns extra blocking issues."""
    workbook_path = Path(workbook_path)
    backup_dir = workbook_path.parent / "backups" / workbook_path.stem
    backup_dir.mkdir(parents=True, exist_ok=True)
    temp_path: Path | None = None

    try:
        with writer_lock(workbook_path):
            # Excel may have opened the workbook after the caller's pre-check.
            if workbook_path.with_name(f"~${workbook_path.name}").exists():
                return _locked_result()
            if workbook_fingerprint(workbook_path) != source_fingerprint:
                return ApplyResult(False, "Workbook changed during apply", (
                    ValidationIssue("stale_fingerprint", "Workbook changed after preview"),
                ))

            timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            backup_path = backup_dir / f"{workbook_path.stem}-{timestamp}.xlsx"
            shutil.copy2(workbook_path, backup_path)

            temp_handle = tempfile.NamedTemporaryFile(
                prefix=".finance-preview-",
                suffix=".xlsx",
                dir=workbook_path.parent,
                delete=False,
            )
            temp_path = Path(temp_handle.name)
            temp_handle.close()
            write(workbook_path, temp_path)

            post_schema = read_snapshot(temp_path)
            issues = list(post_schema.issues)
            from .excel import validate_excel_classification
            issues.extend(
                issue for issue in validate_excel_classification(post_schema)
                if issue.severity == "error"
            )
            issues.extend(verify(post_schema))
            if issues:
                temp_path.unlink(missing_ok=True)
                return ApplyResult(False, "Temporary workbook failed validation", tuple(issues), str(backup_path))

            os.replace(temp_path, workbook_path)

            log_issues: tuple[ValidationIssue, ...] = ()
            try:
                log_dir = workbook_path.parent.parent / "local-data"
                log_dir.mkdir(parents=True, exist_ok=True)
                record = {
                    "timestamp": datetime.now().isoformat(timespec="seconds"),
                    **audit,
                    "result": "success",
                }
                with (log_dir / "import-log.jsonl").open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(record, sort_keys=True) + "\n")
            except OSError:
                log_issues = (ValidationIssue(
                    code="audit_log_failed",
                    message="The workbook was updated, but the audit log could not be written.",
                    severity="warning",
                ),)
            return ApplyResult(True, "Workbook updated successfully", issues=log_issues, backup_path=str(backup_path))
    except Exception as exc:
        if isinstance(exc, BlockingIOError) and temp_path is None:
            return _locked_result()  # writer_lock: another writer holds the workbook
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
        return ApplyResult(False, f"Write failed safely: {exc}", (
            ValidationIssue("write_failed", f"Original workbook was retained. Backup location: {backup_dir}"),
        ), str(backup_dir) if backup_dir.exists() else None)
