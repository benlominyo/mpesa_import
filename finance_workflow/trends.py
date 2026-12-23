"""Monthly trends and unusual expenses: the one implementation the API, web app and R dashboard share."""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Iterable

from .models import LedgerTransaction, WorkbookSnapshot
from .schema import transaction_period
from .sqlite_store import to_minor_units

__all__ = [
    "MonthTrend", "UnusualExpense", "filter_transactions", "monthly_trends", "transaction_period", "unusual_expenses",
]


@dataclass(frozen=True)
class MonthTrend:
    period: str
    income_minor: int
    expense_minor: int
    net_minor: int
    savings_rate: float | None
    expense_3mo_avg_minor: int | None
    expense_mom_change_minor: int | None


@dataclass(frozen=True)
class UnusualExpense:
    period: str
    source_sheet: str
    source_row: int
    description: str
    expense_minor: int
    robust_z: float


MAX_FILLED_GAP_MONTHS = 12


def _month_index(period: str) -> int:
    return int(period[:4]) * 12 + int(period[5:7]) - 1


def _next_period(period: str) -> str:
    year, month = int(period[:4]), int(period[5:7])
    return f"{year + month // 12:04d}-{month % 12 + 1:02d}"


def filter_transactions(
    snapshot: WorkbookSnapshot, period: str | None = None, category: str | None = None,
) -> tuple[LedgerTransaction, ...]:
    return tuple(
        tx for tx in snapshot.transactions
        if (period is None or transaction_period(tx) == period)
        and (category is None or (tx.category or "") == category)
    )


def monthly_trends(transactions: Iterable[LedgerTransaction]) -> tuple[MonthTrend, ...]:
    totals: dict[str, list[int]] = {}
    for tx in transactions:
        period = transaction_period(tx)
        if period is None:
            continue
        income_expense = totals.setdefault(period, [0, 0])
        income_expense[0] += to_minor_units(tx.income) or 0
        income_expense[1] += to_minor_units(tx.expenses) or 0
    if not totals:
        return ()

    # A gap of up to a year becomes zero months, so the 3-month window stays calendar-true.
    # A longer gap (usually a mistyped year) is not filled; the window restarts after it.
    periods: list[tuple[str, bool]] = []
    for period in sorted(totals):
        if periods and _month_index(period) - _month_index(periods[-1][0]) <= MAX_FILLED_GAP_MONTHS + 1:
            while periods[-1][0] != period:
                periods.append((_next_period(periods[-1][0]), False))
        else:
            periods.append((period, bool(periods)))

    out: list[MonthTrend] = []
    expenses: list[int] = []
    for period, restarts in periods:
        if restarts:
            expenses = []
        income, expense = totals.get(period, (0, 0))
        net = income - expense
        expenses.append(expense)
        out.append(MonthTrend(
            period=period,
            income_minor=income,
            expense_minor=expense,
            net_minor=net,
            savings_rate=net / income if income > 0 else None,
            expense_3mo_avg_minor=round(sum(expenses[-3:]) / 3) if len(expenses) >= 3 else None,
            expense_mom_change_minor=expense - expenses[-2] if len(expenses) >= 2 else None,
        ))
    return tuple(out)


def unusual_expenses(
    transactions: Iterable[LedgerTransaction], threshold: float = 3.5, min_rows: int = 5,
) -> tuple[UnusualExpense, ...]:
    """Robust z-score (Iglewicz and Hoaglin): 0.6745 * (x - median) / MAD, per month."""
    by_period: dict[str, list[tuple[LedgerTransaction, int]]] = {}
    for tx in transactions:
        period = transaction_period(tx)
        amount = to_minor_units(tx.expenses) or 0
        if period is not None and amount > 0:
            by_period.setdefault(period, []).append((tx, amount))

    flagged: list[UnusualExpense] = []
    for period, rows in by_period.items():
        if len(rows) < min_rows:
            continue
        amounts = [amount for _, amount in rows]
        centre = median(amounts)
        spread = median(abs(amount - centre) for amount in amounts)
        if spread == 0:
            continue
        for tx, amount in rows:
            z = 0.6745 * (amount - centre) / spread
            if z > threshold:
                flagged.append(UnusualExpense(
                    period=period, source_sheet=tx.source_sheet, source_row=tx.source_row,
                    description=tx.description, expense_minor=amount, robust_z=round(z, 2),
                ))
    return tuple(sorted(flagged, key=lambda item: -item.robust_z))
