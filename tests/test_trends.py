from __future__ import annotations

from datetime import date
from pathlib import Path

from finance_workflow.models import LedgerTransaction
from finance_workflow.report import build_money_pulse
from finance_workflow.trends import monthly_trends, transaction_period, unusual_expenses
from finance_workflow.workbook import read_snapshot
from tests.fixtures.workbooks import create_supported_workbook


def _rows(periods, income, expenses, description="Synthetic row"):
    return tuple(
        LedgerTransaction(
            month=None, date=f"{period}-01", description=description, category=None,
            income=inc, expenses=exp, balance=None, source_sheet=period, source_row=index + 4, period=period,
        )
        for index, (period, inc, exp) in enumerate(zip(periods, income, expenses))
    )


def test_monthly_trends_net_savings_avg_change() -> None:
    rows = _rows(["2026-01", "2026-01", "2026-02", "2026-03", "2026-03"],
                 [1000, None, None, 2000, None], [None, 600, 300, None, 900])

    trends = monthly_trends(rows)

    assert [t.period for t in trends] == ["2026-01", "2026-02", "2026-03"]
    assert [t.income_minor for t in trends] == [100000, 0, 200000]
    assert [t.expense_minor for t in trends] == [60000, 30000, 90000]
    assert [t.net_minor for t in trends] == [40000, -30000, 110000]
    assert [t.savings_rate for t in trends] == [0.4, None, 0.55]
    assert [t.expense_3mo_avg_minor for t in trends] == [None, None, 60000]
    assert [t.expense_mom_change_minor for t in trends] == [None, -30000, 60000]


def test_monthly_trends_fill_missing_months_with_zero() -> None:
    trends = monthly_trends(_rows(["2026-03", "2026-01"], [None, 5], [10, 20]))

    assert [t.period for t in trends] == ["2026-01", "2026-02", "2026-03"]
    assert (trends[1].income_minor, trends[1].expense_minor, trends[1].net_minor) == (0, 0, 0)


def test_monthly_trends_cross_year_boundary() -> None:
    trends = monthly_trends(_rows(["2025-12", "2026-01"], [None, None], [1, 2]))

    assert [t.period for t in trends] == ["2025-12", "2026-01"]


def test_monthly_trends_empty() -> None:
    assert monthly_trends(()) == ()


def test_unusual_expenses_flags_outlier_and_skips_thin_or_flat_months() -> None:
    rows = (
        _rows(["2026-01"] * 6, [None] * 6, [100, 110, 95, 105, 98, 2000])
        + _rows(["2026-02"] * 4, [None] * 4, [10, 10, 10, 9000])
        + _rows(["2026-03"] * 6, [None] * 6, [50] * 6)
    )

    flagged = unusual_expenses(rows)

    assert [(u.period, u.expense_minor) for u in flagged] == [("2026-01", 200000)]
    assert flagged[0].robust_z > 3.5


def test_transaction_period_falls_back_to_date() -> None:
    base = _rows(["2026-02"], [None], [1])[0]
    from dataclasses import replace

    assert transaction_period(replace(base, period=None, date="2026-02-03")) == "2026-02"
    assert transaction_period(replace(base, period=None, date="garbage")) is None


def test_money_pulse_and_trends_agree(tmp_path: Path) -> None:
    snapshot = read_snapshot(create_supported_workbook(tmp_path / "w.xlsx"))
    trends = {t.period: t for t in monthly_trends(snapshot.transactions)}
    assert trends

    report = build_money_pulse(snapshot, as_of=date(2026, 12, 15), completed_months=11)
    for period in report.periods:
        if period.period in trends:
            assert round(period.income_total * 100) == trends[period.period].income_minor
            assert round(period.expense_total * 100) == trends[period.period].expense_minor


def test_long_gap_is_not_filled_and_restarts_the_window() -> None:
    # A typo year (2206) must not produce thousands of zero months.
    trends = monthly_trends(_rows(["2026-01", "2026-02", "2026-03", "2206-01"], [None] * 4, [10, 20, 30, 40]))

    assert [t.period for t in trends] == ["2026-01", "2026-02", "2026-03", "2206-01"]
    assert trends[3].expense_3mo_avg_minor is None
    assert trends[3].expense_mom_change_minor is None


def test_gap_of_twelve_months_is_still_filled() -> None:
    trends = monthly_trends(_rows(["2026-01", "2027-02"], [None, None], [10, 20]))

    assert len(trends) == 14


def test_blank_category_filter_selects_rows_without_category(tmp_path: Path) -> None:
    from dataclasses import replace

    from finance_workflow.trends import filter_transactions

    snapshot = read_snapshot(create_supported_workbook(tmp_path / "w.xlsx"))
    rows = (replace(snapshot.transactions[0], category=None),) + snapshot.transactions[1:]
    snapshot = replace(snapshot, transactions=rows)

    assert filter_transactions(snapshot, category="") == tuple(tx for tx in rows if not tx.category)
    assert filter_transactions(snapshot, category="")
