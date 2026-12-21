"""Synthetic tests for the versioned SQLite query index."""

from __future__ import annotations

import math
import os
import sqlite3
import stat
from datetime import date

import pytest

from finance_workflow.models import LedgerTransaction, WorkbookSnapshot
from finance_workflow.sqlite_store import (
    CacheRefreshResult,
    MonthlySqlSummary,
    TransactionFilters,
    TransactionPage,
    cache_status,
    initialize_database,
    query_monthly_sql,
    query_transactions,
    refresh_from_snapshot,
    to_minor_units,
)
from finance_workflow.taxonomy import (
    Merchant,
    MerchantAlias,
    TaxonomyNode,
    TransactionLabel,
)


def _synthetic_snapshot(
    fingerprint: str = "fp-1",
    taxonomy_nodes: tuple[TaxonomyNode, ...] | None = None,
    transactions: tuple[LedgerTransaction, ...] | None = None,
    labels: tuple[TransactionLabel, ...] | None = None,
) -> WorkbookSnapshot:
    if taxonomy_nodes is None:
        taxonomy_nodes = (
            TaxonomyNode(
                label_id="purpose:food",
                dimension="purpose",
                display_name="Food",
                parent_id=None,
                active=True,
            ),
            TaxonomyNode(
                label_id="purpose:groceries",
                dimension="purpose",
                display_name="Groceries",
                parent_id="purpose:food",
                active=True,
            ),
            TaxonomyNode(
                label_id="flow:expense",
                dimension="flow",
                display_name="Expense",
                parent_id=None,
                active=True,
            ),
            TaxonomyNode(
                label_id="tag:weekly",
                dimension="tag",
                display_name="Weekly",
                parent_id=None,
                active=True,
            ),
            TaxonomyNode(
                label_id="tag:essential",
                dimension="tag",
                display_name="Essential",
                parent_id=None,
                active=True,
            ),
        )
    if transactions is None:
        transactions = (
            LedgerTransaction(
                month="2026-01",
                date=date(2026, 1, 5),
                description="Synthetic Grocer A",
                category="Groceries",
                income=None,
                expenses=123.45,
                balance=500.00,
                source_sheet="2026-01",
                source_row=2,
                period="2026-01",
                transaction_id="tx-1",
            ),
            LedgerTransaction(
                month="2026-01",
                date=date(2026, 1, 10),
                description="Synthetic Salary",
                category="Income",
                income=1000.00,
                expenses=None,
                balance=1500.00,
                source_sheet="2026-01",
                source_row=3,
                period="2026-01",
                transaction_id="tx-2",
            ),
            LedgerTransaction(
                month="2026-02",
                date=date(2026, 2, 1),
                description="Quote's Shop -- test",
                category=None,
                income=None,
                expenses=50.00,
                balance=1450.00,
                source_sheet="2026-02",
                source_row=2,
                period="2026-02",
                transaction_id="tx-3",
            ),
        )
    if labels is None:
        labels = (
            TransactionLabel(
                transaction_id="tx-1",
                dimension="purpose",
                label_id="purpose:groceries",
                assignment_method="manual",
                review_status="owner-approved",
            ),
            TransactionLabel(
                transaction_id="tx-1",
                dimension="flow",
                label_id="flow:expense",
                assignment_method="manual",
                review_status="owner-approved",
            ),
            TransactionLabel(
                transaction_id="tx-1",
                dimension="tag",
                label_id="tag:weekly",
                assignment_method="manual",
                review_status="owner-approved",
            ),
            TransactionLabel(
                transaction_id="tx-1",
                dimension="tag",
                label_id="tag:essential",
                assignment_method="manual",
                review_status="owner-approved",
            ),
            TransactionLabel(
                transaction_id="tx-2",
                dimension="purpose",
                label_id="purpose:food",
                assignment_method="approved_rule",
                review_status="pending",
            ),
        )
    return WorkbookSnapshot(
        path="synthetic.xlsx",
        fingerprint_sha256=fingerprint,
        month_sheets=("2026-01", "2026-02"),
        transactions=transactions,
        taxonomy_nodes=taxonomy_nodes,
        merchants=(
            Merchant(merchant_id="m-1", display_name="Synthetic Grocer", active=True),
        ),
        merchant_aliases=(
            MerchantAlias(
                alias_id="a-1",
                merchant_id="m-1",
                normalized_pattern="synthetic grocer",
                match_type="contains",
                active=True,
            ),
        ),
        transaction_labels=labels,
    )


def test_to_minor_units_exact_conversion() -> None:
    assert to_minor_units(None) is None
    assert to_minor_units(0.0) == 0
    assert to_minor_units(123.45) == 12345
    assert to_minor_units(19.99) == 1999
    with pytest.raises(ValueError):
        to_minor_units(math.nan)
    with pytest.raises(ValueError):
        to_minor_units(math.inf)


def test_initialize_database_creates_schema_and_migrations(tmp_path) -> None:
    db_path = tmp_path / "finance.sqlite3"
    initialize_database(db_path)

    with sqlite3.connect(db_path) as conn:
        versions = conn.execute("SELECT version FROM schema_migrations").fetchall()
        assert versions == [(1,)]

        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert {
            "schema_migrations",
            "workbook_state",
            "transactions",
            "taxonomy_nodes",
            "merchants",
            "merchant_aliases",
            "transaction_labels",
        }.issubset(tables)


def test_schema_enforces_foreign_keys_and_checks(tmp_path) -> None:
    db_path = tmp_path / "finance.sqlite3"
    initialize_database(db_path)

    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO taxonomy_nodes (label_id, dimension, parent_id, display_name, active)
                VALUES ('bad', 'invalid_dim', NULL, 'Bad', 1)
                """
            )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO merchant_aliases (alias_id, merchant_id, normalized_pattern, match_type, active)
                VALUES ('a-missing', 'no-such-merchant', 'abc', 'exact', 1)
                """
            )
        # Cross-dimension label must be rejected by composite FK
        conn.execute(
            """
            INSERT INTO transactions (transaction_id, period, date_iso, description, source_sheet, source_row)
            VALUES ('tx-x', '2026-01', '2026-01-01', 'Test', '2026-01', 1)
            """
        )
        conn.execute(
            """
            INSERT INTO taxonomy_nodes (label_id, dimension, parent_id, display_name, active)
            VALUES ('flow:expense', 'flow', NULL, 'Expense', 1)
            """
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO transaction_labels (transaction_id, dimension, label_id, assignment_method, review_status)
                VALUES ('tx-x', 'purpose', 'flow:expense', 'manual', 'owner-approved')
                """
            )


def test_restrictive_permissions_on_posix(tmp_path) -> None:
    db_dir = tmp_path / "restricted"
    db_path = db_dir / "finance.sqlite3"
    initialize_database(db_path)
    if os.name != "nt":
        assert stat.S_IMODE(db_dir.stat().st_mode) == 0o700
        assert stat.S_IMODE(db_path.stat().st_mode) == 0o600


def test_refresh_and_cache_status_lifecycle(tmp_path) -> None:
    db_path = tmp_path / "local-data" / "finance.sqlite3"
    snapshot = _synthetic_snapshot(fingerprint="fp-1")

    assert cache_status(db_path, "fp-1", "tax-1") == "missing"

    result = refresh_from_snapshot(db_path, snapshot, taxonomy_fingerprint="tax-1")
    assert isinstance(result, CacheRefreshResult)
    assert result.transaction_count == 3
    assert result.taxonomy_node_count == 5
    assert result.label_count == 5
    assert cache_status(db_path, "fp-1", "tax-1") == "current"
    assert cache_status(db_path, "fp-2", "tax-1") == "stale"
    assert cache_status(db_path, "fp-1", "tax-2") == "stale"


def test_query_transactions_filters_pagination_and_parameterization(tmp_path) -> None:
    db_path = tmp_path / "finance.sqlite3"
    snapshot = _synthetic_snapshot()
    refresh_from_snapshot(db_path, snapshot, taxonomy_fingerprint="tax-1")

    page = query_transactions(
        db_path,
        TransactionFilters(page=1, page_size=2, period="2026-01"),
    )
    assert isinstance(page, TransactionPage)
    assert page.total == 2
    assert len(page.items) == 2
    assert page.items[0]["transaction_id"] == "tx-1"
    assert page.items[0]["expense_minor"] == 12345
    assert page.items[0]["income_minor"] is None
    assert sorted(page.items[0]["tag_names"]) == ["Essential", "Weekly"]
    assert page.items[0]["exception_reason"] == ""

    # Quote-like search text must be safely parameterized
    quote_page = query_transactions(
        db_path,
        TransactionFilters(q="Quote's Shop --"),
    )
    assert quote_page.total == 1
    assert quote_page.items[0]["transaction_id"] == "tx-3"

    injection_page = query_transactions(
        db_path,
        TransactionFilters(q="' OR 1=1 --"),
    )
    assert injection_page.total == 0

    approved_page = query_transactions(
        db_path,
        TransactionFilters(review_status="owner-approved"),
    )
    assert approved_page.total == 1
    assert approved_page.items[0]["transaction_id"] == "tx-1"


def test_query_monthly_sql_matches_python_aggregates(tmp_path) -> None:
    db_path = tmp_path / "finance.sqlite3"
    snapshot = _synthetic_snapshot()
    refresh_from_snapshot(db_path, snapshot, taxonomy_fingerprint="tax-1")

    summary = query_monthly_sql(db_path, "2026-01")
    assert isinstance(summary, MonthlySqlSummary)
    assert summary.period == "2026-01"
    assert summary.income_minor == 100000
    assert summary.expense_minor == 12345
    assert summary.transaction_count == 2
    assert summary.classified_count == 1
    assert summary.unclassified_count == 1

    empty_summary = query_monthly_sql(db_path, "2026-12")
    assert empty_summary.transaction_count == 0
    assert empty_summary.income_minor == 0
    assert empty_summary.expense_minor == 0
