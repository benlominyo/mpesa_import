"""Read-only, privacy-minimized finance summaries."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime

from .models import MoneyPulsePeriod, MoneyPulseReport, WorkbookSnapshot
from .sqlite_store import to_minor_units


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
            "income_minor": 0,
            "expenses_minor": 0,
            "categories_minor": {},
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

        # Sum exact integer cents; convert to currency only when building the report.
        income_minor = to_minor_units(transaction.income) or 0
        expenses_minor = to_minor_units(transaction.expenses) or 0
        values["income_minor"] = int(values["income_minor"]) + income_minor
        values["expenses_minor"] = int(values["expenses_minor"]) + expenses_minor

        if transaction.category in allowed_categories and transaction.expenses is not None:
            categories = values["categories_minor"]
            assert isinstance(categories, dict)
            category = transaction.category
            categories[category] = categories.get(category, 0) + expenses_minor

    periods = tuple(
        MoneyPulsePeriod(
            period=period,
            income_total=int(values["income_minor"]) / 100,
            expense_total=int(values["expenses_minor"]) / 100,
            net_total=(int(values["income_minor"]) - int(values["expenses_minor"])) / 100,
            expense_totals_by_category={
                category: amount_minor / 100
                for category, amount_minor in dict(values["categories_minor"]).items()
            },
        )
        for period, values in aggregates.items()
    )
    issue_counts = dict(sorted(Counter(issue.code for issue in snapshot.issues).items()))
    return MoneyPulseReport(periods=periods, issue_counts=issue_counts)
