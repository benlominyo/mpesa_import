"""Read-only, privacy-minimized finance summaries."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime

from .models import MoneyPulsePeriod, MoneyPulseReport, WorkbookSnapshot


def _as_date(value: date | datetime | str | None) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        return None

    text = value.strip()
    try:
        return date.fromisoformat(text)
    except ValueError:
        try:
            return datetime.fromisoformat(text).date()
        except ValueError:
            return None


def _period_name(year_month_index: int) -> str:
    year, month_zero_based = divmod(year_month_index, 12)
    return f"{year:04d}-{month_zero_based + 1:02d}"


def build_money_pulse(
    snapshot: WorkbookSnapshot,
    *,
    as_of: date,
    completed_months: int = 3,
) -> MoneyPulseReport:
    """Build aggregate totals for the latest completed calendar months.

    Transaction descriptions, row coordinates, workbook paths, and issue
    messages are deliberately not included in the returned report.
    """
    if completed_months < 0:
        raise ValueError("completed_months must be non-negative")

    current_month_index = as_of.year * 12 + as_of.month - 1
    month_indexes = range(current_month_index - completed_months, current_month_index)
    aggregates: dict[str, dict[str, object]] = {}
    for index in month_indexes:
        period = _period_name(index)
        aggregates[period] = {
            "income": 0.0,
            "expenses": 0.0,
            "categories": {},
        }

    allowed_categories = set(snapshot.category_choices)
    for transaction in snapshot.transactions:
        transaction_date = _as_date(transaction.date)
        if transaction_date is None:
            continue

        period = f"{transaction_date.year:04d}-{transaction_date.month:02d}"
        values = aggregates.get(period)
        if values is None:
            continue

        income = transaction.income or 0.0
        expenses = transaction.expenses or 0.0
        values["income"] = float(values["income"]) + income
        values["expenses"] = float(values["expenses"]) + expenses

        if transaction.category in allowed_categories and transaction.expenses is not None:
            categories = values["categories"]
            assert isinstance(categories, dict)
            category = transaction.category
            categories[category] = categories.get(category, 0.0) + expenses

    periods = tuple(
        MoneyPulsePeriod(
            period=period,
            income_total=float(values["income"]),
            expense_total=float(values["expenses"]),
            net_total=float(values["income"]) - float(values["expenses"]),
            expense_totals_by_category=dict(values["categories"]),
        )
        for period, values in aggregates.items()
    )
    issue_counts = dict(sorted(Counter(issue.code for issue in snapshot.issues).items()))
    return MoneyPulseReport(periods=periods, issue_counts=issue_counts)
