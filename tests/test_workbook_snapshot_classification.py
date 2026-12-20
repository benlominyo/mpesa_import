from pathlib import Path

from finance_workflow.dataframe import snapshot_frame
from finance_workflow.workbook import read_snapshot
from tests.fixtures.workbooks import create_period_alias_workbook, create_wrong_year_workbook


def test_read_snapshot_exposes_period_and_classification_tables(tmp_path: Path) -> None:
    workbook = create_period_alias_workbook(tmp_path / "period_alias.xlsx")
    snapshot = read_snapshot(workbook)

    assert not snapshot.issues
    assert {transaction.period for transaction in snapshot.transactions} == {"2026-01", "2026-02"}
    assert {transaction.transaction_id for transaction in snapshot.transactions} == {"tx-2026-01", "tx-2026-02"}
    assert len(snapshot.taxonomy_nodes) == 1
    assert len(snapshot.merchant_aliases) == 1
    assert len(snapshot.transaction_labels) == 1

    frame = snapshot_frame(snapshot)
    assert list(frame.columns) == [
        "transaction_id", "period", "month", "date", "description", "category",
        "income", "expenses", "balance", "source_sheet", "source_row",
    ]
    assert str(frame["period"].dtype) == "string"


def test_read_snapshot_rejects_wrong_year_destination(tmp_path: Path) -> None:
    workbook = create_wrong_year_workbook(tmp_path / "wrong_year.xlsx")
    snapshot = read_snapshot(workbook)

    assert snapshot.issues
    assert any(issue.code == "wrong_year_destination" for issue in snapshot.issues)
