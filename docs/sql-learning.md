# Learning SQL on the local finance index

This guide teaches the SQL behind the review app's ledger and analytics
pages. Every example builds its own **synthetic** database from a generated
workbook. Never point these examples at `data/workbooks/`, `data/statements/`
or `local-data/`.

## What the database is

- Excel is the canonical ledger. The SQLite file is a **read index** that is
  rebuilt from the workbook by `refresh_from_snapshot`. Never write to it to
  change the ledger: a refresh replaces whatever you wrote.
- Money is stored as integers in **minor units**: KES cents. Columns ending in
  `_minor` hold them. `12550` means KES 125.50. Integers add up exactly, while
  floating-point values (such as `125.5`) can drift. Divide by 100 only to
  display a value.
- A label has a `review_status`. `pending` is a suggestion that nobody has
  approved. `owner-approved` is the owner's decision. Analytics count only
  `owner-approved` Purposes as classified.

## Setup: a synthetic database

Run this from the repository root with `PYTHONPATH=. .venv/bin/python`, so
the `tests` fixtures can be imported. It writes a
generated workbook with two text-dated rows (`01/05/26` and `02/02/26`) and
builds an index from it in a temporary folder.

```python
import sqlite3
import tempfile
from pathlib import Path

from finance_workflow.sqlite_store import refresh_from_snapshot
from finance_workflow.taxonomy import taxonomy_fingerprint
from finance_workflow.workbook import read_snapshot
from tests.fixtures.workbooks import create_period_alias_workbook

folder = Path(tempfile.mkdtemp())
snapshot = read_snapshot(create_period_alias_workbook(folder / "synthetic.xlsx"))
db_path = folder / "index.sqlite3"
refresh_from_snapshot(
    db_path, snapshot, taxonomy_fingerprint(snapshot.taxonomy_nodes, snapshot.merchant_aliases)
)

conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
```

The tables you will use:

| Table | One row per | Key columns |
|---|---|---|
| `transactions` | ledger row | `transaction_id`, `period` (`YYYY-MM`), `date_iso` (`YYYY-MM-DD`), `description`, `income_minor`, `expense_minor` |
| `taxonomy_nodes` | Purpose, Flow or Tag | `label_id`, `dimension`, `parent_id`, `display_name`, `active` |
| `transaction_labels` | label on a transaction | `transaction_id`, `dimension`, `label_id`, `assignment_method`, `review_status` |

## 1. SELECT and WHERE, with parameters

```python
rows = conn.execute(
    "SELECT date_iso, income_minor FROM transactions WHERE period = ? ORDER BY date_iso",
    ("2026-01",),
).fetchall()
print([dict(r) for r in rows])
# [{'date_iso': '2026-01-05', 'income_minor': 1000}]
```

The `?` is a **parameter**. SQLite receives the value separately from the
SQL text, so a value can never change the query. Never build SQL with
f-strings or `+`:

```python
period = "2026-01' OR '1'='1"
conn.execute("SELECT COUNT(*) FROM transactions WHERE period = ?", (period,)).fetchone()[0]
# 0: the whole string is compared as one period, so nothing matches
```

`date_iso` is ISO text, so sorting it as text sorts it by date. The workbook's
`01/05/26` became `2026-01-05` when the index was built.

## 2. GROUP BY with sums and counts

```python
for r in conn.execute(
    """
    SELECT period,
           COUNT(*)                         AS transaction_count,
           COALESCE(SUM(income_minor), 0)   AS income_minor,
           COALESCE(SUM(expense_minor), 0)  AS expense_minor
    FROM transactions
    GROUP BY period
    ORDER BY period
    """
):
    print(dict(r))
# {'period': '2026-01', 'transaction_count': 1, 'income_minor': 1000, 'expense_minor': 0}
# {'period': '2026-02', 'transaction_count': 1, 'income_minor': 1000, 'expense_minor': 0}
```

`SUM` returns `NULL` when every value is `NULL`, for example a month with no
expenses. `COALESCE(..., 0)` turns that into 0. An empty month has no rows at
all, so it does not appear in a `GROUP BY` result. The app's
`query_monthly_sql` asks for one period with `WHERE period = ?`, so an empty
month returns zeros.

## 3. JOIN across transactions, labels and taxonomy

Show each transaction with its approved Purpose name, or nothing when it has
none:

```python
for r in conn.execute(
    """
    SELECT t.date_iso, n.display_name AS purpose, tl.review_status
    FROM transactions t
    LEFT JOIN transaction_labels tl
           ON tl.transaction_id = t.transaction_id
          AND tl.dimension = 'purpose'
          AND tl.review_status = 'owner-approved'
    LEFT JOIN taxonomy_nodes n
           ON n.label_id = tl.label_id
          AND n.dimension = tl.dimension
    ORDER BY t.date_iso
    """
):
    print(dict(r))
# {'date_iso': '2026-01-05', 'purpose': 'Synthetic Purpose', 'review_status': 'owner-approved'}
# {'date_iso': '2026-02-02', 'purpose': None, 'review_status': None}
```

- `LEFT JOIN` keeps every transaction, even one without a label. An inner
  `JOIN` would drop the February row.
- The `review_status = 'owner-approved'` condition sits in the `ON` clause.
  In `WHERE`, it would drop unlabelled rows and turn the query back into an
  inner join.
- Labels join to `taxonomy_nodes` on both `label_id` and `dimension`, the same
  pair the foreign key uses.

## 4. Classified versus unclassified

This is the count the analytics page shows:

```python
r = conn.execute(
    """
    SELECT COUNT(*) AS transaction_count,
           SUM(EXISTS (
               SELECT 1 FROM transaction_labels tl
               WHERE tl.transaction_id = t.transaction_id
                 AND tl.dimension = 'purpose'
                 AND tl.review_status = 'owner-approved'
           )) AS classified_count
    FROM transactions t
    WHERE t.period = ?
    """,
    ("2026-01",),
).fetchone()
print(dict(r))
# {'transaction_count': 1, 'classified_count': 1}
```

A `pending` label does not count, because a suggestion is not a decision.

## Next steps

- Read `query_monthly_sql` and `query_transactions` in
  `finance_workflow/sqlite_store.py` to see these patterns in the app.
- `tests/test_sqlite_store.py` checks that the SQL totals equal the Python
  totals for the same synthetic workbook.
