"""Synthetic tests for the versioned SQLite query index."""

from __future__ import annotations

import math
import os
import sqlite3
import stat
from datetime import date
from pathlib import Path

import pytest

from finance_workflow import sqlite_store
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
                match_type="prefix",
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
        assert versions == [(5,)]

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


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes are not available")
def test_existing_default_data_directory_is_restricted_on_posix(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "local-data" / "finance.sqlite3"
    monkeypatch.setattr(sqlite_store, "DEFAULT_SQLITE_PATH", db_path)
    db_dir = db_path.parent
    db_dir.mkdir()
    os.chmod(db_dir, 0o755)

    initialize_database(db_path)

    assert stat.S_IMODE(db_dir.stat().st_mode) == 0o700


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes are not available")
def test_existing_caller_directory_is_not_restricted_on_posix(tmp_path) -> None:
    db_dir = tmp_path / "shared-data"
    db_dir.mkdir()
    os.chmod(db_dir, 0o750)

    initialize_database(db_dir / "finance.sqlite3")

    assert stat.S_IMODE(db_dir.stat().st_mode) == 0o750


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes are not available")
def test_symlink_dotdot_path_does_not_restrict_unrelated_directory(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    redirected_parent = tmp_path / "outside" / "child"
    redirected_parent.mkdir(parents=True)
    caller_data_dir = tmp_path / "outside" / "local-data"
    caller_data_dir.mkdir()
    os.chmod(caller_data_dir, 0o750)
    (tmp_path / "link").symlink_to(redirected_parent, target_is_directory=True)
    db_path = tmp_path / "link" / ".." / "local-data" / "finance.sqlite3"

    initialize_database(db_path)

    assert stat.S_IMODE(caller_data_dir.stat().st_mode) == 0o750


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


def _create_v1_database(db_path) -> None:
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO schema_migrations (version, applied_at) VALUES (1, '2026-12-20T00:00:00+00:00')"
        )
        conn.execute(
            """
            CREATE TABLE workbook_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                fingerprint TEXT NOT NULL,
                taxonomy_fingerprint TEXT NOT NULL,
                refreshed_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE transactions (
                transaction_id TEXT PRIMARY KEY,
                period TEXT,
                date_iso TEXT,
                description TEXT NOT NULL,
                legacy_category TEXT,
                income_minor INTEGER,
                expense_minor INTEGER,
                balance_minor INTEGER,
                source_sheet TEXT NOT NULL,
                source_row INTEGER NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE taxonomy_nodes (
                label_id TEXT PRIMARY KEY,
                dimension TEXT NOT NULL CHECK (dimension IN ('purpose', 'flow', 'tag')),
                parent_id TEXT,
                display_name TEXT NOT NULL,
                active INTEGER NOT NULL CHECK (active IN (0, 1))
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE merchants (
                merchant_id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                active INTEGER NOT NULL CHECK (active IN (0, 1))
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE merchant_aliases (
                alias_id TEXT PRIMARY KEY,
                merchant_id TEXT NOT NULL REFERENCES merchants(merchant_id) ON DELETE CASCADE,
                normalized_pattern TEXT NOT NULL,
                match_type TEXT NOT NULL CHECK (match_type IN ('exact', 'contains', 'regex')),
                active INTEGER NOT NULL CHECK (active IN (0, 1))
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE transaction_labels (
                transaction_id TEXT NOT NULL REFERENCES transactions(transaction_id) ON DELETE CASCADE,
                dimension TEXT NOT NULL CHECK (dimension IN ('purpose', 'flow', 'tag')),
                label_id TEXT NOT NULL REFERENCES taxonomy_nodes(label_id) ON DELETE CASCADE,
                assignment_method TEXT NOT NULL CHECK (
                    assignment_method IN ('manual', 'rule', 'model', 'legacy', 'migration')
                ),
                review_status TEXT NOT NULL CHECK (
                    review_status IN ('pending', 'owner-approved', 'rejected')
                ),
                PRIMARY KEY (transaction_id, dimension, label_id)
            )
            """
        )
        conn.commit()


def test_v1_to_v2_migration_upgrades_existing_db(tmp_path) -> None:
    db_path = tmp_path / "legacy_v1.sqlite3"
    _create_v1_database(db_path)

    snapshot = _synthetic_snapshot(fingerprint="fp-v2")
    result = refresh_from_snapshot(db_path, snapshot, taxonomy_fingerprint="tax-v2")
    assert result.label_count == 5

    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        versions = [r[0] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
        assert versions == [1, 2, 3, 4, 5]
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO transaction_labels (transaction_id, dimension, label_id, assignment_method, review_status)
                VALUES ('tx-3', 'purpose', 'flow:expense', 'manual', 'owner-approved')
                """
            )


def test_v1_to_v2_migration_failure_rolls_back_and_can_retry(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "legacy_v1.sqlite3"
    _create_v1_database(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO transactions (transaction_id, description, source_sheet, source_row) "
            "VALUES ('tx-existing', 'Synthetic legacy row', '2026-01', 2)"
        )
        conn.execute(
            "INSERT INTO taxonomy_nodes (label_id, dimension, parent_id, display_name, active) "
            "VALUES ('purpose:food', 'purpose', NULL, 'Food', 1)"
        )
        conn.execute(
            "INSERT INTO transaction_labels "
            "(transaction_id, dimension, label_id, assignment_method, review_status) "
            "VALUES ('tx-existing', 'purpose', 'purpose:food', 'rule', 'owner-approved')"
        )

    migrate = sqlite_store._migrate_v1_to_v2

    def migrate_then_fail(conn) -> None:
        migrate(conn)
        raise RuntimeError("injected failure after schema replacement")

    monkeypatch.setattr(sqlite_store, "_migrate_v1_to_v2", migrate_then_fail)
    with pytest.raises(RuntimeError, match="injected failure"):
        initialize_database(db_path)

    with sqlite3.connect(db_path) as conn:
        versions = [row[0] for row in conn.execute("SELECT version FROM schema_migrations")]
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        labels = conn.execute(
            "SELECT assignment_method FROM transaction_labels WHERE transaction_id = 'tx-existing'"
        ).fetchall()
    assert versions == [1]
    assert "taxonomy_nodes_v2" not in tables
    assert labels == [("rule",)]

    monkeypatch.setattr(sqlite_store, "_migrate_v1_to_v2", migrate)
    initialize_database(db_path)

    with sqlite3.connect(db_path) as conn:
        versions = [row[0] for row in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
        labels = conn.execute(
            "SELECT transaction_id, label_id, assignment_method, review_status "
            "FROM transaction_labels WHERE transaction_id = 'tx-existing'"
        ).fetchall()
    assert versions == [1, 2, 3, 4, 5]
    assert labels == [("tx-existing", "purpose:food", "approved_rule", "owner-approved")]


from finance_workflow.sqlite_store import (
    DEFAULT_SQLITE_PATH,
    TransactionFilters,
    _connect,
    cache_status as _cache_status,
    initialize_database,
    query_transactions,
    refresh_from_snapshot as _refresh_from_snapshot,
)
from finance_workflow.taxonomy import taxonomy_fingerprint as _taxonomy_fingerprint
from finance_workflow.workbook import read_snapshot as _read_snapshot
from tests.fixtures.workbooks import create_period_alias_workbook, create_supported_workbook


def _refreshed_index(tmp_path, workbook):
    snap = _read_snapshot(workbook)
    tfp = _taxonomy_fingerprint(snap.taxonomy_nodes, snap.merchant_aliases)
    db = tmp_path / "index.sqlite3"
    _refresh_from_snapshot(db, snap, tfp)
    return db, snap, tfp


def test_prefix_alias_refreshes(tmp_path: Path) -> None:
    wb = create_period_alias_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")
    db, snap, tfp = _refreshed_index(tmp_path, wb)

    assert _cache_status(db, snap.fingerprint_sha256, tfp) == "current"


def test_v2_index_upgrades_and_forces_refresh(tmp_path: Path) -> None:
    wb = create_supported_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")
    before = wb.read_bytes()
    db = tmp_path / "index.sqlite3"
    conn = sqlite3.connect(str(db))
    conn.executescript(
        """
        CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
        INSERT INTO schema_migrations VALUES (2, '2026-12-01T00:00:00+00:00');
        CREATE TABLE workbook_state (
            id INTEGER PRIMARY KEY CHECK (id = 1), fingerprint TEXT NOT NULL,
            taxonomy_fingerprint TEXT NOT NULL, refreshed_at TEXT NOT NULL);
        INSERT INTO workbook_state VALUES (1, 'old-fp', 'old-tfp', '2026-12-01T00:00:00+00:00');
        CREATE TABLE merchants (
            merchant_id TEXT PRIMARY KEY, display_name TEXT NOT NULL, active INTEGER NOT NULL);
        INSERT INTO merchants VALUES ('m1', 'Synthetic Shop', 1);
        CREATE TABLE merchant_aliases (
            alias_id TEXT PRIMARY KEY,
            merchant_id TEXT NOT NULL REFERENCES merchants(merchant_id) ON DELETE CASCADE,
            normalized_pattern TEXT NOT NULL,
            match_type TEXT NOT NULL CHECK (match_type IN ('exact', 'contains', 'regex')),
            active INTEGER NOT NULL CHECK (active IN (0, 1)));
        INSERT INTO merchant_aliases VALUES ('a1', 'm1', 'synthetic shop', 'exact', 1);
        """
    )
    conn.commit()
    conn.close()

    initialize_database(db)

    snap = _read_snapshot(wb)
    tfp = _taxonomy_fingerprint(snap.taxonomy_nodes, snap.merchant_aliases)
    assert _cache_status(db, snap.fingerprint_sha256, tfp) != "current"
    with _connect(db) as check:
        assert check.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0] == sqlite_store.SCHEMA_VERSION
        assert check.execute("SELECT COUNT(*) FROM merchant_aliases WHERE alias_id = 'a1'").fetchone()[0] == 1
        check.execute(
            "INSERT INTO merchant_aliases VALUES ('a2', 'm1', 'shop', 'prefix', 1)"
        )
    assert wb.read_bytes() == before


def test_pending_filter_excludes_owner_approved_purpose(tmp_path: Path) -> None:
    wb = create_period_alias_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")
    db, _snap, _tfp = _refreshed_index(tmp_path, wb)

    pending = query_transactions(db, TransactionFilters(page=1, page_size=100, period=None, review_status="pending", q=None))
    approved = query_transactions(db, TransactionFilters(page=1, page_size=100, period=None, review_status="owner-approved", q=None))

    assert {item["transaction_id"] for item in pending.items} == {"tx-2026-02"}
    assert {item["transaction_id"] for item in approved.items} == {"tx-2026-01"}


def test_default_path_is_repo_anchored() -> None:
    repo_root = Path(sqlite_store.__file__).resolve().parents[1]
    assert DEFAULT_SQLITE_PATH.is_absolute()
    assert DEFAULT_SQLITE_PATH == repo_root / "local-data" / "finance.sqlite3"


def test_cache_status_is_read_only_and_locked_index_is_stale(tmp_path: Path, monkeypatch) -> None:
    wb = create_supported_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")
    db, snap, tfp = _refreshed_index(tmp_path, wb)
    chmod_calls: list[object] = []
    monkeypatch.setattr(os, "chmod", lambda *args, **kwargs: chmod_calls.append(args))

    assert _cache_status(db, snap.fingerprint_sha256, tfp) == "current"
    assert chmod_calls == []

    holder = sqlite3.connect(str(db), isolation_level=None)
    holder.execute("BEGIN EXCLUSIVE")
    try:
        assert _cache_status(db, snap.fingerprint_sha256, tfp) == "stale"
    finally:
        holder.execute("ROLLBACK")
        holder.close()


def test_chmod_failure_raises_on_posix(tmp_path: Path, monkeypatch) -> None:
    if os.name == "nt":
        pytest.skip("POSIX permission check")

    def refuse(*args, **kwargs):
        raise PermissionError("synthetic chmod refusal")

    monkeypatch.setattr(os, "chmod", refuse)
    with pytest.raises(OSError):
        _connect(tmp_path / "new-dir" / "index.sqlite3")


def test_text_dates_are_indexed_as_iso_and_sorted(tmp_path: Path) -> None:
    wb = create_period_alias_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")
    db, _snap, _tfp = _refreshed_index(tmp_path, wb)

    items = query_transactions(
        db, TransactionFilters(page=1, page_size=100, period=None, review_status=None, q=None)
    ).items

    assert [item["date_iso"] for item in items] == ["2026-01-05", "2026-02-02"]


def test_v3_index_upgrades_to_v4_and_forces_refresh(tmp_path: Path) -> None:
    wb = create_supported_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")
    db, snap, tfp = _refreshed_index(tmp_path, wb)
    with sqlite3.connect(str(db)) as conn:
        conn.execute("DELETE FROM schema_migrations")
        conn.execute("INSERT INTO schema_migrations (version, applied_at) VALUES (3, '2026-12-21T00:00:00+00:00')")
    before = wb.read_bytes()

    initialize_database(db)

    assert _cache_status(db, snap.fingerprint_sha256, tfp) != "current"
    with sqlite3.connect(str(db)) as conn:
        assert conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0] == sqlite_store.SCHEMA_VERSION
    assert wb.read_bytes() == before


def test_refresh_requires_taxonomy_fingerprint(tmp_path: Path) -> None:
    wb = create_supported_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")
    with pytest.raises(TypeError):
        _refresh_from_snapshot(tmp_path / "i.sqlite3", _read_snapshot(wb))


def test_monthly_sql_for_empty_month_is_zero(tmp_path: Path) -> None:
    db, _snap, _tfp = _refreshed_index(tmp_path, create_supported_workbook(tmp_path / "w.xlsx"))

    summary = query_monthly_sql(db, "2026-07")

    assert (summary.income_minor, summary.expense_minor, summary.transaction_count) == (0, 0, 0)
    assert (summary.classified_count, summary.unclassified_count) == (0, 0)


def test_monthly_sql_unsupported_period_is_bound_not_interpolated(tmp_path: Path) -> None:
    db, _snap, _tfp = _refreshed_index(tmp_path, create_supported_workbook(tmp_path / "w.xlsx"))

    for period in ("2026-13", "January", "2026-01' OR '1'='1"):
        assert query_monthly_sql(db, period).transaction_count == 0


def test_monthly_sql_matches_python_for_text_dated_rows(tmp_path: Path) -> None:
    from finance_workflow.report import build_money_pulse

    wb = create_period_alias_workbook(tmp_path / "w.xlsx")
    db, snap, _tfp = _refreshed_index(tmp_path, wb)
    pulse = {p.period: p for p in build_money_pulse(snap, as_of=date(2026, 3, 1), completed_months=2).periods}

    for period in ("2026-01", "2026-02"):
        summary = query_monthly_sql(db, period)
        assert summary.transaction_count == 1
        assert summary.income_minor == to_minor_units(pulse[period].income_total)
        assert summary.expense_minor == to_minor_units(pulse[period].expense_total)
    assert query_monthly_sql(db, "2026-01").classified_count == 1
    assert query_monthly_sql(db, "2026-02").classified_count == 0


def test_index_from_older_schema_is_stale_until_refreshed(tmp_path) -> None:
    # An index built before the shared period rule keeps old periods; it must not report "current".
    db_path = tmp_path / "finance.sqlite3"
    snapshot = _synthetic_snapshot(fingerprint="fp-1")
    refresh_from_snapshot(db_path, snapshot, taxonomy_fingerprint="tax-1")
    with sqlite3.connect(db_path) as conn:
        conn.execute("DELETE FROM schema_migrations WHERE version > 4")

    assert cache_status(db_path, "fp-1", "tax-1") == "stale"

    refresh_from_snapshot(db_path, snapshot, taxonomy_fingerprint="tax-1")
    assert cache_status(db_path, "fp-1", "tax-1") == "current"


def test_query_transactions_shows_merchant_from_alias(tmp_path) -> None:
    db_path = tmp_path / "finance.sqlite3"
    refresh_from_snapshot(db_path, _synthetic_snapshot(), taxonomy_fingerprint="tax-1")

    items = {i["description"]: i for i in query_transactions(db_path, TransactionFilters(page=1, page_size=25)).items}

    assert items["Synthetic Grocer A"]["merchant"] == "Synthetic Grocer"
    assert items["Synthetic Salary"]["merchant"] is None


def test_query_transactions_orders_newest_year_first_then_by_date(tmp_path) -> None:
    from dataclasses import replace

    snapshot = _synthetic_snapshot()
    days = (date(2025, 3, 1), date(2026, 1, 5), date(2025, 1, 2))
    rows = tuple(replace(tx, date=d, period=f"{d:%Y-%m}") for tx, d in zip(snapshot.transactions, days))
    db_path = tmp_path / "finance.sqlite3"
    refresh_from_snapshot(db_path, replace(snapshot, transactions=rows), taxonomy_fingerprint="tax-1")

    items = query_transactions(db_path, TransactionFilters(page=1, page_size=25)).items

    assert [i["date_iso"] for i in items] == ["2026-01-05", "2025-01-02", "2025-03-01"]
