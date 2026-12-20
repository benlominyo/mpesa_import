#!/usr/bin/env python3
"""Import M-Pesa statement rows into a personal finance workbook.

Supports:
- PDF statements (.pdf, including password-protected statements)
- XLSX statements (.xlsx, preferred for spreadsheets)
- CSV/TSV statements (.csv, .tsv, .txt)

The script looks for a header row containing fields like:
Receipt No, Completion Time, Details, Transaction Status, Paid In, Withdrawn, Balance

It appends rows into a ledger workbook with columns:
Month | Date (MM,DD,YY) | Description | Category | Income | Expenses | Balance
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import getpass
import re
import sys
from copy import copy
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional, TypeAlias

from openpyxl import Workbook, load_workbook

from finance_workflow.models import ApplyResult, ChangePreview, ValidationIssue
from finance_workflow.operations import apply_preview, preview_import

StatementRow: TypeAlias = Iterable[object | None]


HEADER_ALIASES = {
    "receipt no": "receipt_no",
    "receipt no.": "receipt_no",
    "receipt number": "receipt_no",
    "completion time": "completion_time",
    "details": "details",
    "transaction details": "details",
    "transaction status": "status",
    "status": "status",
    "paid in": "paid_in",
    "income": "paid_in",
    "withdrawn": "withdrawn",
    "expense": "withdrawn",
    "balance": "balance",
}

CATEGORY_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(data bundles?|bundles?|safaricom data)\b", re.I), "Data"),
    (re.compile(r"\b(uber|bolt|matatu|boda|taxi|transport)\b", re.I), "Transport"),
    (re.compile(r"\b(kiosk|food|grocery|groceries|market)\b", re.I), "Food"),
    (re.compile(r"\b(water|electric|kplc|rent|insurance|bill)\b", re.I), "Utilities"),
    (re.compile(r"\b(airtime)\b", re.I), "Phone"),
    (re.compile(r"\b(friend|family|mum|mom|dad|brother|sister|transfer to|customer transfer)\b", re.I), "Personal"),
    (re.compile(r"\b(deposit of funds|cash deposit|agent till|income)\b", re.I), "Income"),
]


@dataclass
class Txn:
    completion_time: dt.datetime
    details: str
    status: str
    paid_in: Optional[float]
    withdrawn: Optional[float]
    balance: Optional[float]


def norm_header(value: str) -> str:
    cleaned = re.sub(r"[^\w\s]", " ", value.strip().lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def parse_number(value) -> Optional[float]:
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


def parse_dt(value) -> dt.datetime:
    if isinstance(value, dt.datetime):
        return value
    if isinstance(value, dt.date):
        return dt.datetime.combine(value, dt.time())
    text = str(value).strip()
    if not text:
        raise ValueError("empty datetime")

    fmts = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%d/%m/%Y",
        "%m/%d/%Y %H:%M:%S",
        "%m/%d/%Y %H:%M",
        "%m/%d/%Y",
    ]
    for fmt in fmts:
        try:
            return dt.datetime.strptime(text, fmt)
        except ValueError:
            pass
    # Try ISO-like strings with timezone suffixes removed.
    cleaned = re.sub(r"\s+[A-Z]{2,5}$", "", text)
    try:
        return dt.datetime.fromisoformat(cleaned)
    except ValueError as e:
        raise ValueError(f"Could not parse datetime: {value!r}") from e


def categorize(details: str) -> str:
    for pattern, category in CATEGORY_RULES:
        if pattern.search(details or ""):
            return category
    return "Uncategorized"


def find_header_row_and_map(rows: Iterable[StatementRow]) -> tuple[int, dict[str, int]]:
    for idx, row in enumerate(rows, start=1):
        mapped: dict[str, int] = {}
        for col_idx, value in enumerate(row):
            if value is None:
                continue
            key = HEADER_ALIASES.get(norm_header(str(value)))
            if key:
                mapped[key] = col_idx
        if {"completion_time", "details", "status"}.issubset(mapped):
            return idx, mapped
    raise ValueError("Could not find M-Pesa statement header row")


def extract_from_xlsx(path: Path) -> list[Txn]:
    wb = load_workbook(path, data_only=True)
    ws = wb[wb.sheetnames[0]]
    rows = list(ws.iter_rows(values_only=True))
    header_row_idx, cols = find_header_row_and_map(rows)

    txns: list[Txn] = []
    for row in rows[header_row_idx:]:
        if not any(cell is not None and str(cell).strip() for cell in row):
            continue
        status = str(row[cols["status"]]).strip() if row[cols["status"]] is not None else ""
        details = str(row[cols["details"]]).strip() if row[cols["details"]] is not None else ""
        if not details:
            continue
        details = " ".join(details.split())
        completion_raw = row[cols["completion_time"]]
        try:
            completion_time = parse_dt(completion_raw)
        except Exception:
            continue

        txns.append(
            Txn(
                completion_time=completion_time,
                details=details,
                status=status,
                paid_in=parse_number(row[cols.get("paid_in", -1)]) if "paid_in" in cols else None,
                withdrawn=parse_number(row[cols.get("withdrawn", -1)]) if "withdrawn" in cols else None,
                balance=parse_number(row[cols.get("balance", -1)]) if "balance" in cols else None,
            )
        )
    return txns


def extract_from_csv(path: Path) -> list[Txn]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        sample = f.read(4096)
        f.seek(0)
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        reader = csv.reader(f, dialect)
        rows = list(reader)

    header_row_idx, cols = find_header_row_and_map(rows)
    txns: list[Txn] = []
    for row in rows[header_row_idx:]:
        if not any(cell.strip() for cell in row if cell is not None):
            continue
        status = row[cols["status"]].strip() if row[cols["status"]] else ""
        details = row[cols["details"]].strip() if row[cols["details"]] else ""
        if not details:
            continue
        details = " ".join(details.split())
        try:
            completion_time = parse_dt(row[cols["completion_time"]])
        except Exception:
            continue

        txns.append(
            Txn(
                completion_time=completion_time,
                details=details,
                status=status,
                paid_in=parse_number(row[cols["paid_in"]]) if "paid_in" in cols else None,
                withdrawn=parse_number(row[cols["withdrawn"]]) if "withdrawn" in cols else None,
                balance=parse_number(row[cols["balance"]]) if "balance" in cols else None,
            )
        )
    return txns


def extract_from_pdf(path: Path, password: Optional[str] = None) -> list[Txn]:
    try:
        import pdfplumber
        from pdfminer.pdfdocument import PDFPasswordIncorrect
    except ImportError as exc:
        raise SystemExit(
            "PDF support requires 'pdfplumber' and its 'pdfminer.six' dependency. "
            "Install project dependencies with:\n"
            "    python -m pip install -r requirements.txt"
        ) from exc

    pdf = None
    try:
        try:
            pdf = pdfplumber.open(path, password=password)
        except PDFPasswordIncorrect:
            if password is None and sys.stdin.isatty():
                prompt_pw = getpass.getpass("Enter PDF password (e.g. ID number): ")
                try:
                    pdf = pdfplumber.open(path, password=prompt_pw)
                except PDFPasswordIncorrect:
                    raise SystemExit("Incorrect password for encrypted PDF.")
            elif password is None:
                raise SystemExit(
                    "PDF is password-protected. Please provide the password using --password <password>."
                )
            else:
                raise SystemExit("Incorrect password for encrypted PDF.")
        except Exception as e:
            if "password" in str(e).lower() or "encrypted" in str(e).lower():
                raise SystemExit(
                    f"Failed to open encrypted PDF: {e}. Provide the password with --password <password>."
                )
            raise

        txns: list[Txn] = []
        last_cols: Optional[dict[str, int]] = None

        for page in pdf.pages:
            tables = page.extract_tables()
            has_statement_header = any(
                {HEADER_ALIASES.get(norm_header(str(value))) for value in row if value is not None}
                >= {"completion_time", "details", "status"}
                for table in tables
                for row in table
            )
            if not tables or (last_cols is None and not has_statement_header):
                tables = page.extract_tables(
                    table_settings={"vertical_strategy": "text", "horizontal_strategy": "text"}
                )

            for table in tables:
                if not table:
                    continue

                header_idx: Optional[int] = None
                cols: Optional[dict[str, int]] = None
                for idx, row in enumerate(table):
                    mapped: dict[str, int] = {}
                    for col_idx, val in enumerate(row):
                        if val is None:
                            continue
                        k = HEADER_ALIASES.get(norm_header(str(val)))
                        if k:
                            mapped[k] = col_idx
                    if {"completion_time", "details", "status"}.issubset(mapped):
                        header_idx = idx
                        cols = mapped
                        last_cols = cols
                        break

                if cols is None:
                    if last_cols is not None:
                        first_row = table[0]
                        if "completion_time" in last_cols and last_cols["completion_time"] < len(first_row):
                            try:
                                parse_dt(first_row[last_cols["completion_time"]])
                                cols = last_cols
                                header_idx = -1
                            except Exception:
                                continue
                        else:
                            continue
                    else:
                        continue

                assert header_idx is not None
                for row in table[header_idx + 1:]:
                    if not any(cell is not None and str(cell).strip() for cell in row):
                        continue

                    status_raw = row[cols["status"]] if cols["status"] < len(row) else None
                    status = str(status_raw).strip() if status_raw is not None else ""

                    details_raw = row[cols["details"]] if cols["details"] < len(row) else None
                    details = str(details_raw).strip() if details_raw is not None else ""
                    if not details:
                        continue
                    details = " ".join(details.split())

                    comp_raw = row[cols["completion_time"]] if cols["completion_time"] < len(row) else None
                    if comp_raw is None:
                        continue
                    try:
                        completion_time = parse_dt(comp_raw)
                    except Exception:
                        continue

                    paid_in = (
                        parse_number(row[cols["paid_in"]])
                        if "paid_in" in cols and cols["paid_in"] < len(row)
                        else None
                    )
                    withdrawn = (
                        parse_number(row[cols["withdrawn"]])
                        if "withdrawn" in cols and cols["withdrawn"] < len(row)
                        else None
                    )
                    balance = (
                        parse_number(row[cols["balance"]])
                        if "balance" in cols and cols["balance"] < len(row)
                        else None
                    )

                    txns.append(
                        Txn(
                            completion_time=completion_time,
                            details=details,
                            status=status,
                            paid_in=paid_in,
                            withdrawn=withdrawn,
                            balance=balance,
                        )
                    )
        return txns
    finally:
        if pdf is not None:
            pdf.close()


def load_transactions(path: Path, password: Optional[str] = None) -> list[Txn]:
    suffix = path.suffix.lower()
    if suffix == ".xlsx":
        return extract_from_xlsx(path)
    if suffix in {".csv", ".tsv", ".txt"}:
        return extract_from_csv(path)
    if suffix == ".pdf":
        return extract_from_pdf(path, password=password)
    raise SystemExit(f"Unsupported source format: {path.suffix}")


def find_last_data_row(ws) -> int:
    last = 1
    for r in range(1, ws.max_row + 1):
        if any(ws.cell(r, c).value is not None for c in range(1, 8)):
            last = r
    return last


def append_transactions(target: Path, txns: list[Txn], dry_run: bool = False) -> int:
    if not target.exists() or target.stat().st_size == 0:
        wb = Workbook()
        ws = wb.active
        if ws is None:
            raise RuntimeError("Could not create the ledger worksheet")
        ws.title = "Ledger"
        ws.append(["Month", "Date (MM,DD,YY)", "Description", "Category", "Income", "Expenses", "Balance"])
        if not dry_run:
            wb.save(target)
    else:
        wb = load_workbook(target)
        ws = wb.active
        if ws is None:
            raise ValueError(f"Workbook has no active worksheet: {target}")
    last_row = find_last_data_row(ws)
    row = last_row + 1

    count = 0
    for txn in txns:
        if txn.status and txn.status.lower() != "completed":
            continue

        month = txn.completion_time.month
        income = abs(txn.paid_in) if txn.paid_in is not None else None
        expenses = abs(txn.withdrawn) if txn.withdrawn is not None else None
        category = categorize(txn.details)

        if dry_run:
            print(
                f"{row}: month={month} date={txn.completion_time:%Y-%m-%d} details={txn.details!r} "
                f"category={category} income={income} expenses={expenses} balance={txn.balance}"
            )
            row += 1
        else:
            style_row = row - 1 if row - 1 > 1 else None
            if style_row is not None:
                for col in range(1, 8):
                    source = ws.cell(style_row, col)
                    target_cell = ws.cell(row, col)
                    if source.has_style:
                        target_cell._style = copy(source._style)

            values = (month, txn.completion_time, txn.details, category, income, expenses, txn.balance)
            for col, value in enumerate(values, start=1):
                cell = ws.cell(row, col)
                cell.value = value  # type: ignore[assignment]
            row += 1
        count += 1

    if not dry_run:
        wb.save(target)
    return count


def preview_fixture() -> ChangePreview:
    """Test fixture preview; real commands are produced by preview_import."""
    return ChangePreview(source_fingerprint="fixture")


def preview_fixture_missing() -> ChangePreview:
    return ChangePreview(
        source_fingerprint="",
        issues=(ValidationIssue(code="missing_workbook", message="Workbook not found"),),
    )


def apply_fixture(success: bool) -> ApplyResult:
    return ApplyResult(success=success, message="Fixture result")


def _render_preview(preview: ChangePreview) -> None:
    print("Change preview")
    if not preview.row_proposals:
        print("- No proposed transaction rows")

    for index, proposal in enumerate(preview.row_proposals, start=1):
        after = proposal.after
        date_value = after.get("Date")
        income = after.get("Income")
        expenses = after.get("Expenses")
        direction = f"income {income}" if income is not None else f"expense {expenses}" if expenses is not None else "amount unresolved"
        print(
            f"{index}. {proposal.destination_sheet}: date={date_value} "
            f"description={after.get('Description')!r} {direction} "
            f"category={after.get('Category')!r}"
        )
        print(f"   Category rationale: {proposal.category_rationale or 'Manual review required'}")
        if proposal.duplicate_candidate:
            print("   Duplicate candidate: requires explicit import or skip decision")

    for issue in preview.issues:
        print(f"! [{issue.severity}] {issue.code}: {issue.message}")


def run_cli(argv: list[str] | None = None, *, interactive: bool | None = None, confirm=None) -> int:
    parser = argparse.ArgumentParser(description="Preview and approve M-Pesa ledger imports")
    parser.add_argument("--statement", type=Path, required=True, help="One explicit M-Pesa PDF statement")
    parser.add_argument("--workbook", type=Path, required=True, help="Existing local finance workbook")
    parser.add_argument("--apply", action="store_true", help="Request interactive approval for the rendered preview")
    args = parser.parse_args(argv)

    statement: Path = args.statement
    workbook: Path = args.workbook

    if not statement.is_file():
        print(f"Statement is not a file: {statement}", file=sys.stderr)
        return 2
    if not workbook.is_file():
        print(f"Workbook is missing or is not a file: {workbook}", file=sys.stderr)
        return 2

    preview = preview_import(statement, workbook)
    _render_preview(preview)

    if not args.apply:
        print("Preview only; no workbook changes were made.")
        return 0

    is_interactive = sys.stdin.isatty() if interactive is None else interactive
    if not is_interactive:
        print("Refusing --apply in non-interactive mode.", file=sys.stderr)
        return 2

    blocking = [issue for issue in preview.issues if issue.severity == "error"]
    if blocking:
        print("Preview is blocked; no workbook changes were made.", file=sys.stderr)
        return 2

    if confirm is None:
        answer = input("The spreadsheet must be closed. Apply this preview? [y/N]: ").strip().casefold()
        confirmed = answer in {"y", "yes"}
    else:
        confirmed = bool(confirm())

    if not confirmed:
        print("Apply cancelled; no workbook changes were made.")
        return 2

    result = apply_preview(workbook, preview, confirmed=True)
    if not result.success:
        print(f"Apply failed: {result.message}", file=sys.stderr)
        for issue in result.issues:
            print(f"! [{issue.code}] {issue.message}", file=sys.stderr)
        return 2

    print(f"Apply succeeded: {result.message}")
    return 0


def run_migration_cli(argv: list[str] | None = None, *, interactive: bool | None = None) -> int:
    """Preview or create a separate migration candidate without selecting it active."""
    parser = argparse.ArgumentParser(description="Preview or create a reversible legacy workbook migration")
    parser.add_argument("--source", type=Path, required=True, help="Existing source workbook; never modified")
    parser.add_argument("--candidate", type=Path, required=True, help="Distinct candidate workbook path")
    parser.add_argument("--create", action="store_true", help="Request separate candidate creation")
    parser.add_argument("--confirm", choices=("yes", "no"), help="Explicit candidate confirmation")
    parser.add_argument("--taxonomy-json", type=Path, help="Local JSON taxonomy with nodes, merchants, and aliases")
    parser.add_argument("--decisions-json", type=Path, help="Local JSON owner decisions keyed by preview transaction ID")
    args = parser.parse_args(argv)

    if not args.source.is_file():
        print(f"Source workbook is missing: {args.source}", file=sys.stderr)
        return 2

    from finance_workflow.migration import (
        build_migration_candidate,
        load_migration_decisions_json,
        load_migration_taxonomy_json,
        preview_migration,
        stable_migration_transaction_id,
    )
    from finance_workflow.workbook import read_snapshot

    preview = preview_migration(args.source)
    snapshot = read_snapshot(args.source)
    conflict_count = sum(1 for group in preview.groups if group.needs_row_review)
    print("Migration preview")
    print(f"- Source rows: {preview.source_row_count}")
    print(f"- Income total: {preview.income_total:.2f}")
    print(f"- Expense total: {preview.expense_total:.2f}")
    print(f"- Conflict groups requiring row review: {conflict_count}")
    id_issue_codes = {"duplicate_transaction_id", "malformed_transaction_id"}
    if not any(issue.code in id_issue_codes for issue in preview.issues):
        print("Decision references (transaction ID — source sheet/row; no transaction values):")
        for transaction in snapshot.transactions:
            transaction_id = transaction.transaction_id or stable_migration_transaction_id(
                preview.source_fingerprint, transaction.source_sheet, transaction.source_row,
            )
            print(f"- {transaction_id} — {transaction.source_sheet}!{transaction.source_row}")
    else:
        print("- Existing Transaction ID values are invalid or duplicated; candidate creation is blocked.")
        for issue in preview.issues:
            if issue.code in id_issue_codes:
                print(f"! [{issue.code}] {issue.message}", file=sys.stderr)
    if args.decisions_json is None:
        print("No owner decision file supplied; no owner decisions were collected and a confirmed candidate remains pending/unclassified.")

    if not args.create:
        print("Preview only; source and active-workbook selection unchanged.")
        return 0

    if args.source.resolve() == args.candidate.resolve():
        print("Refusing: source and candidate must be different paths.", file=sys.stderr)
        return 2
    if args.candidate.exists():
        print("Refusing: candidate path already exists.", file=sys.stderr)
        return 2

    is_interactive = sys.stdin.isatty() if interactive is None else interactive
    if not is_interactive and args.confirm is None:
        print("Refusing --create in non-interactive mode.", file=sys.stderr)
        return 2

    confirmed = args.confirm == "yes"
    if args.confirm is None:
        answer = input("Create a separate migration candidate only? [y/N]: ").strip().casefold()
        confirmed = answer in {"y", "yes"}
    if not confirmed:
        print("Candidate creation cancelled; source unchanged.", file=sys.stderr)
        return 2

    if any(issue.code in id_issue_codes for issue in preview.issues):
        print("Candidate creation blocked; source unchanged.", file=sys.stderr)
        return 2

    taxonomy = (snapshot.taxonomy_nodes, snapshot.merchants, snapshot.merchant_aliases)
    if args.taxonomy_json is not None:
        try:
            taxonomy = load_migration_taxonomy_json(args.taxonomy_json)
        except ValueError as error:
            print(f"Candidate creation blocked: {error}.", file=sys.stderr)
            return 2

    decisions = ()
    if args.decisions_json is not None:
        try:
            decisions = load_migration_decisions_json(args.decisions_json)
        except ValueError as error:
            print(f"Candidate creation blocked: {error}.", file=sys.stderr)
            return 2

    result = build_migration_candidate(
        args.source,
        args.candidate,
        taxonomy=taxonomy[0],
        merchants=taxonomy[1],
        aliases=taxonomy[2],
        decisions=decisions,
        confirmed=True,
    )
    if result.issues:
        print("Candidate creation blocked; source unchanged.", file=sys.stderr)
        for issue in result.issues:
            print(f"! [{issue.code}] {issue.message}", file=sys.stderr)
        return 2

    print(f"Candidate created: {args.candidate}")
    if args.decisions_json is None:
        print("The candidate has stable transaction IDs but no collected labels or owner decisions; classification remains pending/unclassified.")
    else:
        print("Only valid owner-approved decisions are approved; supplied non-approved decisions remain pending.")
    print("The source and active workbook selection are unchanged.")
    return 0


def main() -> int:
    return run_cli()


if __name__ == "__main__":
    raise SystemExit(main())
