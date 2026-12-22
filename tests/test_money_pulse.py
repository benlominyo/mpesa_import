"""Behavioral tests for privacy-minimized completed-month reports."""

from dataclasses import asdict
from datetime import date
import json

from finance_workflow.models import LedgerTransaction, ValidationIssue, WorkbookSnapshot
from finance_workflow.report import build_money_pulse


def _transaction(
    when: date | str,
    *,
    description: str,
    category: str | None,
    income: float | None = None,
    expenses: float | None = None,
    month: str | None = None,
    source_row: int = 2,
) -> LedgerTransaction:
    return LedgerTransaction(
        month=month,
        date=when,
        description=description,
        category=category,
        income=income,
        expenses=expenses,
        balance=None,
        source_sheet="synthetic sheet",
        source_row=source_row,
    )


def _snapshot(
    transactions: tuple[LedgerTransaction, ...] = (),
    issues: tuple[ValidationIssue, ...] = (),
) -> WorkbookSnapshot:
    return WorkbookSnapshot(
        path="/private/synthetic/finance.xlsx",
        fingerprint_sha256="synthetic-fingerprint",
        month_sheets=("Jan", "Feb", "Mar", "Apr"),
        transactions=transactions,
        category_choices=("Food", "Transport"),
        issues=issues,
    )


def test_money_pulse_completed_months_and_year_boundary() -> None:
    snapshot = _snapshot(
        (
            _transaction(date(2025, 10, 3), description="oct income", category=None, income=1000),
            _transaction(date(2025, 10, 4), description="oct food", category="Food", expenses=125),
            # A misleading sheet/month label must not override the transaction date.
            _transaction(date(2025, 11, 8), description="nov travel", category="Transport", expenses=50, month="Oct"),
            _transaction(date(2025, 12, 20), description="dec income", category=None, income=200),
            _transaction(date(2026, 1, 2), description="partial current month", category="Food", expenses=999),
            _transaction(date(2024, 12, 31), description="outside window", category="Food", expenses=700),
        )
    )

    report = build_money_pulse(snapshot, as_of=date(2026, 1, 12))

    assert tuple(month.period for month in report.periods) == ("2025-10", "2025-11", "2025-12")
    assert (report.periods[0].income_total, report.periods[0].expense_total, report.periods[0].net_total) == (1000, 125, 875)
    assert report.periods[0].expense_totals_by_category == {"Food": 125}
    assert (report.periods[1].income_total, report.periods[1].expense_total, report.periods[1].net_total) == (0, 50, -50)
    assert report.periods[1].expense_totals_by_category == {"Transport": 50}
    assert (report.periods[2].income_total, report.periods[2].expense_total, report.periods[2].net_total) == (200, 0, 200)


def test_money_pulse_contains_aggregates_not_transaction_text() -> None:
    private_description = "UNIQUE_SYNTHETIC_TRANSACTION_DESCRIPTION_91b7"
    private_receipt = "UNIQUE_SYNTHETIC_RECEIPT_847205"
    snapshot = _snapshot(
        (_transaction(date(2025, 5, 11), description=f"{private_description} {private_receipt}", category="Food", expenses=40),),
        (ValidationIssue("malformed_amount", f"Bad row contains {private_receipt}"),),
    )

    report = build_money_pulse(snapshot, as_of=date(2025, 6, 1), completed_months=1)
    serialized = json.dumps(asdict(report))

    assert "2025-05" in serialized
    assert "40" in serialized
    assert private_description not in serialized
    assert private_receipt not in serialized
    assert snapshot.path not in serialized
    assert "source_row" not in serialized
    assert "source_sheet" not in serialized
    assert "message" not in serialized


def test_money_pulse_reports_empty_and_quality_issue_counts() -> None:
    snapshot = _snapshot(
        (_transaction("not-a-date", description="malformed synthetic row", category="Food", expenses=12),),
        (
            ValidationIssue("malformed_date", "Bad date on synthetic source row 8", coordinate="Jan!8"),
            ValidationIssue("malformed_amount", "Bad income value on synthetic source row 9", coordinate="Feb!9"),
            ValidationIssue("malformed_amount", "Bad expense value on synthetic source row 10", coordinate="Mar!10"),
        ),
    )

    report = build_money_pulse(snapshot, as_of=date(2025, 4, 18))

    assert tuple(month.period for month in report.periods) == ("2025-01", "2025-02", "2025-03")
    assert all(month.income_total == month.expense_total == month.net_total == 0 for month in report.periods)
    assert all(month.expense_totals_by_category == {} for month in report.periods)
    assert report.issue_counts == {"malformed_date": 1, "malformed_amount": 2}


def test_money_pulse_sums_are_exact_in_cents() -> None:
    from datetime import date as _date
    from finance_workflow.models import LedgerTransaction as _Tx, WorkbookSnapshot as _Snap
    from finance_workflow.report import build_money_pulse as _pulse

    transactions = tuple(
        _Tx(month="January", date="2026-01-05", description=f"Synthetic {index}", category=None,
            income=None, expenses=0.10, balance=None, source_sheet="January", source_row=index + 5,
            period="2026-01", transaction_id=f"tx-cent-{index}")
        for index in range(10)
    )
    snapshot = _Snap(path="synthetic", fingerprint_sha256="f", transactions=transactions)

    report = _pulse(snapshot, as_of=_date(2026, 2, 1), completed_months=1)

    assert report.periods[-1].expense_total == 1.0


def test_money_pulse_counts_text_dated_rows(tmp_path) -> None:
    from finance_workflow.workbook import read_snapshot
    from tests.fixtures.workbooks import create_period_alias_workbook

    snapshot = read_snapshot(create_period_alias_workbook(tmp_path / "w.xlsx"))

    report = build_money_pulse(snapshot, as_of=date(2026, 3, 1), completed_months=2)

    assert [(p.period, p.income_total) for p in report.periods] == [("2026-01", 10.0), ("2026-02", 10.0)]
