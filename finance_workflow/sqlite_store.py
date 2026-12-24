"""Versioned, rebuildable SQLite query index for the canonical Excel ledger."""

from __future__ import annotations

import math
import os
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Literal

from .models import LedgerTransaction, WorkbookSnapshot
from .schema import parse_ledger_date, transaction_period
from .taxonomy import MerchantAlias, TaxonomyNode

DEFAULT_SQLITE_PATH = Path(__file__).resolve().parents[1] / "local-data" / "finance.sqlite3"
SCHEMA_VERSION = 5

CacheStatus = Literal["current", "stale", "missing"]


@dataclass(frozen=True)
class CacheRefreshResult:
    """Aggregate counts returned after rebuilding the SQLite index."""

    fingerprint: str
    taxonomy_fingerprint: str
    transaction_count: int
    taxonomy_node_count: int
    merchant_count: int
    alias_count: int
    label_count: int


@dataclass(frozen=True)
class TransactionFilters:
    """Validated query parameters for paginated transaction reads."""

    page: int = 1
    page_size: int = 25
    period: str | None = None
    review_status: str | None = None
    q: str | None = None


@dataclass(frozen=True)
class TransactionPage:
    """Paginated transaction rows returned from SQLite."""

    items: tuple[dict[str, Any], ...]
    page: int
    page_size: int
    total: int


@dataclass(frozen=True)
class MonthlySqlSummary:
    """SQL-derived monthly totals and classification coverage."""

    period: str
    income_minor: int
    expense_minor: int
    transaction_count: int
    classified_count: int
    unclassified_count: int


def to_minor_units(amount: float | int | None) -> int | None:
    """Convert a numeric currency amount to exact integer minor units (cents)."""
    if amount is None:
        return None
    if isinstance(amount, float) and (math.isnan(amount) or math.isinf(amount)):
        raise ValueError("Currency amount must be finite.")
    dec = Decimal(str(amount))
    return int((dec * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _connect(db_path: Path | str) -> sqlite3.Connection:
    path = Path(db_path)
    parent_existed = path.parent.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        default_data_dir = DEFAULT_SQLITE_PATH.parent.resolve(strict=False)
        requested_data_dir = path.parent.resolve(strict=False)
        is_existing_app_data_dir = (
            parent_existed
            and requested_data_dir == default_data_dir
            and not path.parent.is_symlink()
        )
    except (OSError, RuntimeError):
        # If symlink resolution fails, do not change permissions on an
        # existing directory whose ownership cannot be established safely.
        is_existing_app_data_dir = False
    if not parent_existed or is_existing_app_data_dir:
        try:
            os.chmod(path.parent, 0o700)
        except OSError:
            if os.name != "nt":
                raise
    conn = sqlite3.connect(str(path))
    try:
        os.chmod(path, 0o600)
    except OSError:
        if os.name != "nt":
            conn.close()
            raise
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


_MERCHANT_ALIASES_DDL = """
    CREATE TABLE IF NOT EXISTS merchant_aliases (
        alias_id TEXT PRIMARY KEY,
        merchant_id TEXT NOT NULL REFERENCES merchants(merchant_id) ON DELETE CASCADE,
        normalized_pattern TEXT NOT NULL,
        match_type TEXT NOT NULL CHECK (match_type IN ('exact', 'prefix')),
        active INTEGER NOT NULL CHECK (active IN (0, 1))
    )
"""


def _record_version(conn: sqlite3.Connection, version: int) -> None:
    conn.execute(
        "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
        (version, datetime.now(timezone.utc).isoformat()),
    )


def _migrate_v2_to_v3(conn: sqlite3.Connection) -> None:
    """Allow prefix aliases: rebuild merchant_aliases and drop cached workbook state."""
    has_aliases = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'merchant_aliases'"
    ).fetchone() is not None
    if has_aliases:
        conn.execute("ALTER TABLE merchant_aliases RENAME TO merchant_aliases_v2")
        conn.execute(_MERCHANT_ALIASES_DDL)
        conn.execute(
            """
            INSERT INTO merchant_aliases (alias_id, merchant_id, normalized_pattern, match_type, active)
            SELECT alias_id, merchant_id, normalized_pattern, match_type, active
            FROM merchant_aliases_v2
            """
        )
        conn.execute("DROP TABLE merchant_aliases_v2")
    else:
        conn.execute(_MERCHANT_ALIASES_DDL)
    conn.execute("DROP TABLE IF EXISTS workbook_state")


def _migrate_v3_to_v4(conn: sqlite3.Connection) -> None:
    """v4 stores date_iso as real ISO dates; drop cached state so every index is rebuilt."""
    conn.execute("DROP TABLE IF EXISTS workbook_state")


def _migrate_v4_to_v5(conn: sqlite3.Connection) -> None:
    """v5 stores periods from the shared transaction_period rule; drop cached state so every index is rebuilt."""
    conn.execute("DROP TABLE IF EXISTS workbook_state")


def _migrate_v1_to_v2(conn: sqlite3.Connection) -> None:
    """Upgrade a v1 SQLite index to v2 (composite FK and OpenAPI-aligned enums)."""
    conn.execute(
        """
        CREATE TABLE taxonomy_nodes_v2 (
            label_id TEXT PRIMARY KEY,
            dimension TEXT NOT NULL CHECK (dimension IN ('purpose', 'flow', 'tag')),
            parent_id TEXT,
            display_name TEXT NOT NULL,
            active INTEGER NOT NULL CHECK (active IN (0, 1)),
            UNIQUE (label_id, dimension)
        )
        """
    )
    conn.execute(
        """
        INSERT INTO taxonomy_nodes_v2 (label_id, dimension, parent_id, display_name, active)
        SELECT label_id, dimension, parent_id, display_name, active
        FROM taxonomy_nodes
        """
    )
    conn.execute("DROP TABLE taxonomy_nodes")
    conn.execute("ALTER TABLE taxonomy_nodes_v2 RENAME TO taxonomy_nodes")

    conn.execute(
        """
        CREATE TABLE transaction_labels_v2 (
            transaction_id TEXT NOT NULL REFERENCES transactions(transaction_id) ON DELETE CASCADE,
            dimension TEXT NOT NULL CHECK (dimension IN ('purpose', 'flow', 'tag')),
            label_id TEXT NOT NULL,
            assignment_method TEXT NOT NULL CHECK (
                assignment_method IN ('manual', 'approved_rule', 'model', 'legacy')
            ),
            review_status TEXT NOT NULL CHECK (
                review_status IN ('pending', 'owner-approved')
            ),
            PRIMARY KEY (transaction_id, dimension, label_id),
            FOREIGN KEY (label_id, dimension) REFERENCES taxonomy_nodes(label_id, dimension) ON DELETE CASCADE
        )
        """
    )
    conn.execute(
        """
        INSERT INTO transaction_labels_v2 (
            transaction_id, dimension, label_id, assignment_method, review_status
        )
        SELECT
            tl.transaction_id,
            tl.dimension,
            tl.label_id,
            CASE WHEN tl.assignment_method = 'rule' THEN 'approved_rule' ELSE tl.assignment_method END,
            tl.review_status
        FROM transaction_labels tl
        JOIN taxonomy_nodes tn
          ON tn.label_id = tl.label_id AND tn.dimension = tl.dimension
        WHERE tl.assignment_method IN ('manual', 'rule', 'approved_rule', 'model', 'legacy')
          AND tl.review_status IN ('pending', 'owner-approved')
        """
    )
    conn.execute("DROP TABLE transaction_labels")
    conn.execute("ALTER TABLE transaction_labels_v2 RENAME TO transaction_labels")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_tx_labels_tx_dim ON transaction_labels(transaction_id, dimension)"
    )


def initialize_database(db_path: Path | str = DEFAULT_SQLITE_PATH) -> None:
    """Create or migrate the SQLite query index schema."""
    with _connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL
            )
            """
        )
        row = conn.execute(
            "SELECT MAX(version) AS max_version FROM schema_migrations"
        ).fetchone()
        current_version = int(row["max_version"]) if row and row["max_version"] is not None else 0
        if current_version >= SCHEMA_VERSION:
            return
        if current_version in (1, 2, 3, 4):
            # SQLite DDL is transactional, but only after an explicit BEGIN.
            # Disable FK enforcement before the transaction because the table
            # rebuild temporarily drops and recreates referenced tables.
            conn.execute("PRAGMA foreign_keys = OFF")
            try:
                conn.execute("BEGIN IMMEDIATE")
                if current_version == 1:
                    _migrate_v1_to_v2(conn)
                    _record_version(conn, 2)
                if current_version <= 2:
                    _migrate_v2_to_v3(conn)
                    _record_version(conn, 3)
                if current_version <= 3:
                    _migrate_v3_to_v4(conn)
                    _record_version(conn, 4)
                _migrate_v4_to_v5(conn)
                _record_version(conn, SCHEMA_VERSION)
                conn.commit()
            except BaseException:
                if conn.in_transaction:
                    conn.rollback()
                raise
            finally:
                conn.execute("PRAGMA foreign_keys = ON")

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS workbook_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                fingerprint TEXT NOT NULL,
                taxonomy_fingerprint TEXT NOT NULL,
                refreshed_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS transactions (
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
            CREATE TABLE IF NOT EXISTS taxonomy_nodes (
                label_id TEXT PRIMARY KEY,
                dimension TEXT NOT NULL CHECK (dimension IN ('purpose', 'flow', 'tag')),
                parent_id TEXT,
                display_name TEXT NOT NULL,
                active INTEGER NOT NULL CHECK (active IN (0, 1)),
                UNIQUE (label_id, dimension)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS merchants (
                merchant_id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                active INTEGER NOT NULL CHECK (active IN (0, 1))
            )
            """
        )
        conn.execute(_MERCHANT_ALIASES_DDL)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS transaction_labels (
                transaction_id TEXT NOT NULL REFERENCES transactions(transaction_id) ON DELETE CASCADE,
                dimension TEXT NOT NULL CHECK (dimension IN ('purpose', 'flow', 'tag')),
                label_id TEXT NOT NULL,
                assignment_method TEXT NOT NULL CHECK (
                    assignment_method IN ('manual', 'approved_rule', 'model', 'legacy')
                ),
                review_status TEXT NOT NULL CHECK (
                    review_status IN ('pending', 'owner-approved')
                ),
                PRIMARY KEY (transaction_id, dimension, label_id),
                FOREIGN KEY (label_id, dimension) REFERENCES taxonomy_nodes(label_id, dimension) ON DELETE CASCADE
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_transactions_period_date ON transactions(period, date_iso)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_tx_labels_tx_dim ON transaction_labels(transaction_id, dimension)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_merchant_aliases_pattern ON merchant_aliases(normalized_pattern, active)"
        )
        conn.execute(
            "INSERT OR IGNORE INTO schema_migrations (version, applied_at) VALUES (?, ?)",
            (SCHEMA_VERSION, datetime.now(timezone.utc).isoformat()),
        )
        conn.commit()


def cache_status(
    db_path: Path | str,
    fingerprint: str | None,
    taxonomy_fingerprint: str | None,
) -> CacheStatus:
    """Return whether the SQLite index is missing, current, or stale.

    Opens the index read-only and never changes its permissions. An index that
    exists but cannot be read (locked, corrupt, or from an older schema) is stale.
    """
    path = Path(db_path)
    if not path.exists():
        return "missing"
    try:
        conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=1.0)
    except sqlite3.DatabaseError:
        return "stale"
    try:
        conn.row_factory = sqlite3.Row
        version = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
        row = conn.execute(
            "SELECT fingerprint, taxonomy_fingerprint FROM workbook_state WHERE id = 1"
        ).fetchone()
    except sqlite3.DatabaseError:
        return "stale"
    finally:
        conn.close()
    if version is None or int(version) < SCHEMA_VERSION:
        return "stale"
    if row is None:
        return "missing"
    if row["fingerprint"] == fingerprint and row["taxonomy_fingerprint"] == taxonomy_fingerprint:
        return "current"
    return "stale"


def _format_date_iso(value: date | datetime | str | None) -> str | None:
    if value is None:
        return None
    parsed = parse_ledger_date(value)
    return parsed.isoformat() if parsed else str(value)


def _tx_id(tx: LedgerTransaction) -> str:
    if tx.transaction_id:
        return tx.transaction_id
    return f"{tx.source_sheet}:{tx.source_row}"


def refresh_from_snapshot(
    db_path: Path | str,
    snapshot: WorkbookSnapshot,
    taxonomy_fingerprint: str,
) -> CacheRefreshResult:
    """Rebuild the SQLite query index transactionally from a validated snapshot."""
    initialize_database(db_path)
    now_iso = datetime.now(timezone.utc).isoformat()

    with _connect(db_path) as conn:
        conn.execute("DELETE FROM transaction_labels")
        conn.execute("DELETE FROM merchant_aliases")
        conn.execute("DELETE FROM merchants")
        conn.execute("DELETE FROM taxonomy_nodes")
        conn.execute("DELETE FROM transactions")
        conn.execute("DELETE FROM workbook_state")

        conn.executemany(
            """
            INSERT INTO transactions (
                transaction_id, period, date_iso, description, legacy_category,
                income_minor, expense_minor, balance_minor, source_sheet, source_row
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    _tx_id(tx),
                    transaction_period(tx),
                    _format_date_iso(tx.date),
                    tx.description,
                    tx.category,
                    to_minor_units(tx.income),
                    to_minor_units(tx.expenses),
                    to_minor_units(tx.balance),
                    tx.source_sheet,
                    tx.source_row,
                )
                for tx in snapshot.transactions
            ],
        )

        conn.executemany(
            """
            INSERT INTO taxonomy_nodes (label_id, dimension, parent_id, display_name, active)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (
                    node.label_id,
                    node.dimension,
                    node.parent_id,
                    node.display_name,
                    1 if node.active else 0,
                )
                for node in snapshot.taxonomy_nodes
            ],
        )

        conn.executemany(
            """
            INSERT INTO merchants (merchant_id, display_name, active)
            VALUES (?, ?, ?)
            """,
            [
                (m.merchant_id, m.display_name, 1 if m.active else 0)
                for m in snapshot.merchants
            ],
        )

        conn.executemany(
            """
            INSERT INTO merchant_aliases (
                alias_id, merchant_id, normalized_pattern, match_type, active
            ) VALUES (?, ?, ?, ?, ?)
            """,
            [
                (
                    a.alias_id,
                    a.merchant_id,
                    a.normalized_pattern,
                    a.match_type,
                    1 if a.active else 0,
                )
                for a in snapshot.merchant_aliases
            ],
        )

        conn.executemany(
            """
            INSERT INTO transaction_labels (
                transaction_id, dimension, label_id, assignment_method, review_status
            ) VALUES (?, ?, ?, ?, ?)
            """,
            [
                (
                    lbl.transaction_id,
                    lbl.dimension,
                    lbl.label_id,
                    lbl.assignment_method,
                    lbl.review_status,
                )
                for lbl in snapshot.transaction_labels
            ],
        )

        conn.execute(
            """
            INSERT INTO workbook_state (id, fingerprint, taxonomy_fingerprint, refreshed_at)
            VALUES (1, ?, ?, ?)
            """,
            (snapshot.fingerprint_sha256, taxonomy_fingerprint, now_iso),
        )
        conn.commit()

    return CacheRefreshResult(
        fingerprint=snapshot.fingerprint_sha256,
        taxonomy_fingerprint=taxonomy_fingerprint,
        transaction_count=len(snapshot.transactions),
        taxonomy_node_count=len(snapshot.taxonomy_nodes),
        merchant_count=len(snapshot.merchants),
        alias_count=len(snapshot.merchant_aliases),
        label_count=len(snapshot.transaction_labels),
    )


def _purpose_path(
    node_id: str | None,
    nodes_by_id: dict[str, tuple[str, str | None]],
) -> str | None:
    if not node_id or node_id not in nodes_by_id:
        return None
    parts: list[str] = []
    cur: str | None = node_id
    seen: set[str] = set()
    while cur and cur in nodes_by_id and cur not in seen:
        seen.add(cur)
        name, parent = nodes_by_id[cur]
        parts.append(name)
        cur = parent
    return " > ".join(reversed(parts))


def query_transactions(
    db_path: Path | str,
    filters: TransactionFilters,
) -> TransactionPage:
    """Query paginated transactions using parameterized SQL."""
    page = max(1, filters.page)
    page_size = max(1, min(100, filters.page_size))
    offset = (page - 1) * page_size

    where_clauses: list[str] = []
    params: list[Any] = []

    if filters.period:
        where_clauses.append("t.period = ?")
        params.append(filters.period)

    if filters.q:
        where_clauses.append("t.description LIKE ? ESCAPE '\\'")
        escaped = filters.q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params.append(f"%{escaped}%")

    if filters.review_status == "pending":
        where_clauses.append(
            """
            NOT EXISTS (
                SELECT 1 FROM transaction_labels tl
                WHERE tl.transaction_id = t.transaction_id
                  AND tl.dimension = 'purpose'
                  AND tl.review_status = 'owner-approved'
            )
            """
        )
    elif filters.review_status:
        where_clauses.append(
            """
            EXISTS (
                SELECT 1 FROM transaction_labels tl
                WHERE tl.transaction_id = t.transaction_id
                  AND tl.dimension = 'purpose'
                  AND tl.review_status = ?
            )
            """
        )
        params.append(filters.review_status)

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

    with _connect(db_path) as conn:
        conn.execute("BEGIN")  # one read snapshot for the count, items and labels
        total_row = conn.execute(
            f"SELECT COUNT(*) AS cnt FROM transactions t {where_sql}",
            params,
        ).fetchone()
        total = int(total_row["cnt"]) if total_row else 0

        rows = conn.execute(
            f"""
            SELECT t.transaction_id, t.period, t.date_iso, t.description,
                   t.income_minor, t.expense_minor
            FROM transactions t
            {where_sql}
            ORDER BY substr(t.date_iso, 1, 4) DESC, t.date_iso ASC, t.source_row ASC, t.transaction_id ASC
            LIMIT ? OFFSET ?
            """,
            [*params, page_size, offset],
        ).fetchall()

        nodes_by_id = {
            r["label_id"]: (r["display_name"], r["parent_id"])
            for r in conn.execute(
                "SELECT label_id, display_name, parent_id FROM taxonomy_nodes"
            ).fetchall()
        }

        aliases = [
            (MerchantAlias(a["alias_id"], a["merchant_id"], a["normalized_pattern"], a["match_type"], True), a["display_name"])
            for a in conn.execute(
                """
                SELECT a.alias_id, a.merchant_id, a.normalized_pattern, a.match_type, m.display_name
                FROM merchant_aliases a JOIN merchants m ON m.merchant_id = a.merchant_id
                WHERE a.active = 1 AND m.active = 1
                """
            ).fetchall()
        ]

        tx_ids = [r["transaction_id"] for r in rows]
        labels_by_tx: dict[str, list[sqlite3.Row]] = {tid: [] for tid in tx_ids}
        if tx_ids:
            placeholders = ",".join("?" for _ in tx_ids)
            label_rows = conn.execute(
                f"""
                SELECT transaction_id, dimension, label_id, assignment_method, review_status
                FROM transaction_labels
                WHERE transaction_id IN ({placeholders})
                """,
                tx_ids,
            ).fetchall()
            for lr in label_rows:
                labels_by_tx[lr["transaction_id"]].append(lr)

    from .operations import alias_matches_description, normalized_alias_pattern  # lazy: operations is heavy

    def merchant_for(description: str) -> str | None:
        # Merchants are stored as description aliases, not per-row labels; show one only when exactly one matches.
        norm = normalized_alias_pattern(description)
        names = {name for alias, name in aliases if alias_matches_description(alias, norm)}
        return next(iter(names)) if len(names) == 1 else None

    items: list[dict[str, Any]] = []
    for r in rows:
        tid = r["transaction_id"]
        tx_labels = labels_by_tx.get(tid, [])
        purpose_id: str | None = None
        flow_name: str | None = None
        tag_names: list[str] = []
        review_status = "pending"
        assignment_method = "manual"

        for lr in tx_labels:
            dim = lr["dimension"]
            lid = lr["label_id"]
            if dim == "purpose":
                purpose_id = lid
                review_status = lr["review_status"]
                assignment_method = lr["assignment_method"]
            elif dim == "flow" and lid in nodes_by_id:
                flow_name = nodes_by_id[lid][0]
            elif dim == "tag" and lid in nodes_by_id:
                tag_names.append(nodes_by_id[lid][0])

        items.append(
            {
                "transaction_id": tid,
                "period": r["period"],
                "date_iso": r["date_iso"],
                "description": r["description"],
                "income_minor": r["income_minor"],
                "expense_minor": r["expense_minor"],
                "purpose_path": _purpose_path(purpose_id, nodes_by_id),
                "flow": flow_name,
                "merchant": merchant_for(r["description"]),
                "tag_names": tag_names,
                "review_status": review_status,
                "assignment_method": assignment_method,
                "exception_reason": "",
            }
        )

    return TransactionPage(
        items=tuple(items),
        page=page,
        page_size=page_size,
        total=total,
    )


def query_monthly_sql(db_path: Path | str, period: str) -> MonthlySqlSummary:
    """Compute monthly income/expense minor totals and classification counts via SQL."""
    with _connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS tx_count,
                COALESCE(SUM(income_minor), 0) AS income_minor,
                COALESCE(SUM(expense_minor), 0) AS expense_minor,
                COALESCE(SUM(
                    CASE WHEN EXISTS (
                        SELECT 1 FROM transaction_labels tl
                        WHERE tl.transaction_id = t.transaction_id
                          AND tl.dimension = 'purpose'
                          AND tl.review_status = 'owner-approved'
                    ) THEN 1 ELSE 0 END
                ), 0) AS classified_count
            FROM transactions t
            WHERE t.period = ?
            """,
            (period,),
        ).fetchone()

    tx_count = int(row["tx_count"]) if row else 0
    classified_count = int(row["classified_count"]) if row else 0
    return MonthlySqlSummary(
        period=period,
        income_minor=int(row["income_minor"]) if row else 0,
        expense_minor=int(row["expense_minor"]) if row else 0,
        transaction_count=tx_count,
        classified_count=classified_count,
        unclassified_count=tx_count - classified_count,
    )
