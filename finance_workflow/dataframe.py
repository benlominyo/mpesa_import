"""Typed pandas conversion at the local analysis boundary."""

from __future__ import annotations

import pandas as pd

from .models import WorkbookSnapshot


def snapshot_frame(snapshot: WorkbookSnapshot) -> pd.DataFrame:
    """Convert a workbook snapshot to stable, nullable analysis columns."""
    rows = []
    for transaction in snapshot.transactions:
        rows.append(
            {
                "transaction_id": transaction.transaction_id,
                "period": transaction.period,
                "month": transaction.month,
                "date": transaction.date,
                "description": transaction.description,
                "category": transaction.category,
                "income": transaction.income,
                "expenses": transaction.expenses,
                "balance": transaction.balance,
                "source_sheet": transaction.source_sheet,
                "source_row": transaction.source_row,
            }
        )

    frame = pd.DataFrame(
        rows,
        columns=(
            "transaction_id",
            "period",
            "month",
            "date",
            "description",
            "category",
            "income",
            "expenses",
            "balance",
            "source_sheet",
            "source_row",
        ),
    )
    frame["transaction_id"] = frame["transaction_id"].astype("string")
    frame["period"] = frame["period"].astype("string")
    frame["month"] = frame["month"].astype("string")
    frame["description"] = frame["description"].astype("string")
    frame["category"] = frame["category"].astype("string")
    frame["source_sheet"] = frame["source_sheet"].astype("string")
    frame["income"] = pd.to_numeric(frame["income"], errors="coerce").astype("Float64")
    frame["expenses"] = pd.to_numeric(frame["expenses"], errors="coerce").astype("Float64")
    frame["balance"] = pd.to_numeric(frame["balance"], errors="coerce").astype("Float64")
    frame["source_row"] = pd.to_numeric(frame["source_row"], errors="coerce").astype("Int64")
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    return frame
