"""Parse one explicitly selected M-Pesa PDF statement."""

from __future__ import annotations

import re
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Iterable

import pdfplumber
from pdfminer.pdfdocument import PDFPasswordIncorrect

from .models import ParsedTransaction, StatementParseResult, ValidationIssue


HEADER_ALIASES = {
    "receipt no": "receipt_number",
    "receipt no.": "receipt_number",
    "receipt number": "receipt_number",
    "completion time": "timestamp",
    "transaction completion time": "timestamp",
    "details": "description",
    "transaction details": "description",
    "transaction status": "status",
    "status": "status",
    "paid in": "paid_in",
    "income": "paid_in",
    "withdrawn": "withdrawn",
    "withdrawn by": "withdrawn",
    "expense": "withdrawn",
    "balance": "balance",
}


def _normalized_header(value: object | None) -> str:
    if value is None:
        return ""
    cleaned = re.sub(r"[^\w\s]", " ", str(value).strip().lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _parse_number(value: object | None) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return None
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    text = text.replace(",", "")
    text = re.sub(r"^[^\d-]+", "", text)
    try:
        return float(text)
    except ValueError:
        return None


def _parse_datetime(value: object | None) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime.combine(value, datetime.min.time())

    text = str(value).strip() if value is not None else ""
    if not text:
        raise ValueError("empty datetime")

    formats = (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%d/%m/%Y",
        "%m/%d/%Y %H:%M:%S",
        "%m/%d/%Y %H:%M",
        "%m/%d/%Y",
    )
    for fmt in formats:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return datetime.fromisoformat(re.sub(r"\s+[A-Z]{2,5}$", "", text))


def _issue(code: str, message: str, **details: str | None) -> ValidationIssue:
    return ValidationIssue(code=code, message=message, **details)


def _find_header(table: Iterable[list[object | None]]) -> tuple[int, dict[str, int]] | None:
    for row_index, row in enumerate(table):
        mapped: dict[str, int] = {}
        for column_index, value in enumerate(row):
            key = HEADER_ALIASES.get(_normalized_header(value))
            if key:
                mapped[key] = column_index
        if {"timestamp", "description", "status"}.issubset(mapped):
            return row_index, mapped
    return None


def _starts_with_timestamp(row: list[object | None], columns: dict[str, int]) -> bool:
    column = columns.get("timestamp")
    if column is None or column >= len(row):
        return False
    try:
        _parse_datetime(row[column])
    except (TypeError, ValueError, OverflowError):
        return False
    return True


def parse_statement(
    path: Path,
    password_provider: Callable[[], str] | None = None,
) -> StatementParseResult:
    """Parse only the explicitly passed PDF and never write or open a workbook."""
    path = Path(path)
    if not path.exists():
        return StatementParseResult(issues=(
            _issue("missing_file", f"Statement file not found: {path}"),
        ))
    if not path.is_file():
        return StatementParseResult(issues=(
            _issue("path_not_file", f"Statement path is not a file: {path}"),
        ))
    if path.suffix.lower() != ".pdf":
        return StatementParseResult(issues=(
            _issue("unsupported_file", f"Only PDF statements are supported: {path.suffix or '<none>'}"),
        ))

    pdf = None
    try:
        try:
            pdf = pdfplumber.open(path)
        except PDFPasswordIncorrect:
            if password_provider is None:
                return StatementParseResult(issues=(
                    _issue("password_required", "The PDF is password-protected"),
                ))
            try:
                password = password_provider()
                pdf = pdfplumber.open(path, password=password)
            except PDFPasswordIncorrect:
                return StatementParseResult(issues=(
                    _issue("incorrect_password", "The PDF password is incorrect"),
                ))
        except Exception as exc:
            message = str(exc)
            if "password" in message.lower() or "encrypted" in message.lower():
                return StatementParseResult(issues=(
                    _issue("password_required", "The PDF is password-protected or unreadable"),
                ))
            return StatementParseResult(issues=(
                _issue("malformed_pdf", f"Could not read PDF: {message}"),
            ))

        accepted: list[ParsedTransaction] = []
        issues: list[ValidationIssue] = []
        excluded: Counter[str] = Counter()
        found_header = False
        last_columns: dict[str, int] | None = None

        for page in pdf.pages:
            tables = page.extract_tables()
            for table in tables:
                if not table:
                    continue
                header = _find_header(table)
                if header is not None:
                    found_header = True
                    header_index, columns = header
                    last_columns = columns
                elif last_columns is not None and _starts_with_timestamp(table[0], last_columns):
                    header_index, columns = -1, last_columns
                else:
                    if any(cell is not None and str(cell).strip() for row in table for cell in row):
                        issues.append(_issue(
                            "unrecognized_table",
                            "A table on this page has no recognizable transaction columns and was skipped",
                            severity="warning",
                        ))
                    continue

                for row_index, row in enumerate(table[header_index + 1:], start=header_index + 2):
                    if not any(cell is not None and str(cell).strip() for cell in row):
                        continue

                    def value(name: str) -> object | None:
                        column = columns.get(name)
                        if column is None or column >= len(row):
                            return None
                        return row[column]

                    timestamp_raw = value("timestamp")
                    description = str(value("description") or "").strip()
                    status = str(value("status") or "").strip()
                    receipt_raw = value("receipt_number")
                    receipt = str(receipt_raw).strip() if receipt_raw is not None else None
                    if not receipt:
                        receipt = None

                    try:
                        timestamp = _parse_datetime(timestamp_raw)
                    except (TypeError, ValueError, OverflowError):
                        timestamp = None

                    paid_in = _parse_number(value("paid_in"))
                    withdrawn = _parse_number(value("withdrawn"))
                    balance = _parse_number(value("balance"))

                    if timestamp is None or not description or not status:
                        issues.append(_issue(
                            "malformed_transaction",
                            f"Transaction row {row_index} has missing or invalid required fields",
                            coordinate=f"page-row-{row_index}",
                        ))
                        continue

                    if status.casefold() != "completed":
                        excluded[status or "Unknown"] += 1
                        continue

                    if paid_in is None and withdrawn is None:
                        issues.append(_issue(
                            "missing_amount",
                            f"Transaction row {row_index} has neither paid-in nor withdrawn amount",
                            coordinate=f"page-row-{row_index}",
                        ))
                        continue

                    accepted.append(ParsedTransaction(
                        timestamp=timestamp,
                        description=" ".join(description.split()),
                        status=status,
                        paid_in=paid_in,
                        withdrawn=withdrawn,
                        balance=balance,
                        receipt_number=receipt,
                    ))

        if not found_header:
            issues.append(_issue(
                "statement_header_missing",
                "The PDF did not contain recognizable M-Pesa transaction columns",
            ))

        return StatementParseResult(
            accepted_transactions=tuple(accepted),
            excluded_status_counts=dict(excluded),
            issues=tuple(issues),
        )
    except Exception as exc:
        return StatementParseResult(issues=(
            _issue("malformed_pdf", f"Could not parse PDF: {exc}"),
        ))
    finally:
        if pdf is not None:
            pdf.close()
