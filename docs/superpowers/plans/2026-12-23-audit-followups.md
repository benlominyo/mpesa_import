# Audit Follow-ups Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the app ready for daily single-user use. Store M-Pesa receipt numbers and use them for duplicate checks. Stop re-reading the workbook on every API call. Compute trends once in Python so the R dashboard and the web app agree. Clean up dead code and the public sample.

**Architecture:** The Excel workbook stays the canonical ledger. A new `Receipt No` column (column I) is read and written by header name. The API keeps the last `WorkbookSnapshot` and reuses it while the file's SHA-256 is unchanged. A new `finance_workflow/trends.py` is the one place that computes monthly trends and unusual expenses. Three callers use it: the API (new `GET /api/v1/analytics/trends`, shown on the web Analytics page), the R dashboard (via reticulate) and the period rule shared with Money Pulse and the SQLite index.

**Tech Stack:** Python 3 (openpyxl, FastAPI on Pydantic v1), R (Shiny, reticulate, testthat), TypeScript + Vite + Vitest.

**Spec:** No spec file. Scope was agreed in chat on 2026-12-23 after the ponytail audit. The decisions are restated under Scope below; that section is binding.

## Scope (agreed 2026-12-23)

- The target is one user, local only. Multi-user hosting is on the backburner, and none of audit findings 1–5 are in scope.
- Finding 6: store the M-Pesa Receipt No and use it for duplicate checks.
- Finding 7: skip the full workbook parse when the workbook is unchanged.
- Finding 8: keep all four interfaces (CLI, R, web, MCP). Debug the R side, and make R and web analytics agree by computing in one place.
- Findings 9, 10 and 11: delete the dead code and `archive/`, and make the sample CSV obviously synthetic.
- Stanbic support is a separate plan, tomorrow. Its Source column and per-source balance are out of scope here.
- Found during planning: the owner's `data/workbooks/finance.xlsx` is an empty, older 7-column template with no Taxonomy or Transaction Labels tables, so Apply fails on it with "Required classification table is unavailable". Task 8 regenerates it from the new template.

## Global Constraints

- Tests and fixtures use synthetic data only. Never read, print or commit real statements, workbooks or rows.
- Money is summed in integer minor units (`to_minor_units`) and converted to KES only for display.
- Python API dependencies stay on Pydantic v1 (`pydantic>=1.10,<2`).
- `finance_workflow/api/openapi.json` is the frozen contract and is edited by hand. Regenerate `web/src/api/types.ts` with `npm run generate:api-types` from `web/`.
- Full gates: `.venv/bin/python -m pytest -q` (with `.venv-mcp` for `tests/test_finance_mcp.py`, as CI does), `RETICULATE_PYTHON=$(pwd)/.venv/bin/python Rscript -e 'testthat::test_dir("R/tests/testthat")'`, and `cd web && npm run typecheck && npm run test:unit && npm run build && PLAYWRIGHT_CHANNEL=chrome npm run test:e2e`.

## Review Focus

1. **A charge row shares its receipt.** M-Pesa lists "Pay Bill Charge" and similar charges as separate rows under the same Receipt No as the payment. These must not be flagged as duplicates of each other, and must not get the same Transaction ID. Pinned in Task 3: `test_charge_row_with_same_receipt_is_not_duplicate`.
2. **The workbook changes behind a cached snapshot.** An Excel save, an Apply, or an Organize/Ledger write must invalidate the cache. Pinned in Task 2: `test_snapshot_rereads_after_file_changes`.
3. **Older workbooks without `Receipt No`.** Workbooks and fixtures that lack the column must import exactly as before: nothing written to column I and the old fuzzy duplicate rule unchanged. Pinned in Task 3: `test_workbook_without_receipt_column_writes_nothing_extra`.
4. **Months with no rows.** Trends fill gaps with zero months, so the 3-month average never spans a missing calendar month. Pinned in Task 4: `test_monthly_trends_fill_missing_months_with_zero`.
5. **A missing workbook.** The cache must not hold an empty snapshot, and status must still report `ready=False`. Pinned in Task 2: `test_missing_workbook_is_not_cached`.

---

### Task 1: Delete dead code, archive, and the real-looking sample name

**Files:**
- Modify: `finance_workflow/operations.py:280-281` (delete `if parsed.accepted_transactions: pass`)
- Delete: `archive/` (whole folder)
- Modify: `README.md:152` (delete the `archive/` bullet)
- Modify: `data/samples/mpesa_sample.csv` (replace `Customer Transfer to WILLY` with `Customer Transfer to SYNTHETIC PAYEE`)

**Interfaces:** none.

- [ ] **Step 1: Make the edits above.** Before deleting, run `grep -rn "archive" --include=*.py --include=*.R --include=*.yml --include=*.md . | grep -v node_modules` and confirm `README.md:152` is the only reference.
- [ ] **Step 2: Run the Python suite.** Run: `.venv/bin/python -m pytest -q`. Expected: same pass count as before (379 passed, 3 skipped).
- [ ] **Step 3: Commit.** `git commit -am "chore: remove dead code, legacy archive, real-looking sample name"` (use `git rm -r archive` first).

---

### Task 2: Reuse the snapshot while the workbook is unchanged

**Files:**
- Modify: `finance_workflow/api/services.py` (`FinanceApiService.__init__`, `FinanceApiService.snapshot`)
- Test: `tests/test_api/test_snapshot_cache.py` (new)

**Interfaces:**
- Produces: `FinanceApiService.snapshot()` keeps its signature and return type. A new private attribute `self._snapshot_cache: WorkbookSnapshot | None`.

- [ ] **Step 1: Write the failing tests.** Use `create_supported_workbook` from `tests.fixtures.workbooks`, and count calls by monkeypatching `finance_workflow.api.services.read_snapshot` with a wrapper around the real function.

```python
def test_snapshot_is_reused_while_workbook_unchanged(tmp_path, monkeypatch):
    # service.status(); service.status(); service.transactions(...) -> read_snapshot called once
    assert calls == 1

def test_snapshot_rereads_after_file_changes(tmp_path, monkeypatch):
    # status(); edit A101 of 'January' with openpyxl and save; status() -> called twice,
    # and the second status().fingerprint differs from the first
    assert calls == 2

def test_missing_workbook_is_not_cached(tmp_path):
    # service on a path that does not exist: status().ready is False twice; then create the
    # workbook at that path: status().ready is True
```

- [ ] **Step 2: Run them.** Run: `.venv/bin/python -m pytest tests/test_api/test_snapshot_cache.py -q`. Expected: the first two FAIL (calls == 3 and 2); the third may already pass.
- [ ] **Step 3: Implement.** In `snapshot()`, compute `workbook_fingerprint(self.workbook_path)` (import from `..workbook`). An `OSError` means no cache hit. If it equals `self._snapshot_cache.fingerprint_sha256`, return the cached snapshot. Otherwise call `read_snapshot`, and store the result only when its `fingerprint_sha256` is non-empty. `WorkbookSnapshot` is a frozen dataclass, so sharing it is safe.
- [ ] **Step 4: Run the tests and the API suite.** Run: `.venv/bin/python -m pytest tests/test_api -q`. Expected: all pass.
- [ ] **Step 5: Measure.** Use the synthetic 5,000-row template workbook method from the audit. Time two consecutive `service.status()` calls. Expected: the second is under 0.2 s (the first is about 2.4 s). Record both numbers in the commit body.
- [ ] **Step 6: Commit.** `git commit -m "perf(api): reuse workbook snapshot while its sha256 is unchanged"`

---

### Task 3: Receipt No column, receipt-based duplicates, stable Transaction ID

**Files:**
- Modify: `finance_workflow/template.py` (`HEADERS` gains `"Receipt No"` as column 9; table ref `A3:I{TABLE_LAST_ROW}`; column I width 13)
- Modify: `finance_workflow/models.py` (`LedgerTransaction` gains `receipt_number: str | None = None` as the last field)
- Modify: `finance_workflow/workbook.py` (`read_snapshot` finds a `receipt no` / `receipt_no` header the same way it finds `tx_column`, and fills `receipt_number`)
- Modify: `finance_workflow/operations.py` (`_write_row_values` writes by header name; duplicate rule; `transaction_id`)
- Test: `tests/test_finance_template.py`, `tests/test_workbook_operations.py`

**Interfaces:**
- Produces: `LedgerTransaction.receipt_number: str | None`. `HEADERS == ("Month","Date","Description","Category","Income","Expenses","Balance","Transaction ID","Receipt No")`.
- Produces: `_write_row_values(sheet, target_row: int, after: Mapping[str, object], header_row: int) -> None`. Its callers in `operations.py` pass `plan.header_rows[sheet_name]`; grep for every caller, including the ledger-edit path.

Duplicate rule for each statement row `t` against the ledger rows `L`, with amounts compared within 0.005:
- **Certain duplicate:** some `L` has the same receipt (case-insensitive) and the same income and expense. The evidence is `"receipt"`.
- **Not a duplicate:** every same-date `L` has a different, non-empty receipt.
- **Otherwise:** the existing fuzzy rule (date plus description or amount), applied only against same-date `L` rows that have no receipt.

A certain duplicate still needs the owner's Import or Skip decision, as today; only the evidence text changes.

Transaction ID: when `t.receipt_number` is present, `uuid5(NAMESPACE_URL, f"mpesa|{receipt}|{description}|{income}|{expenses}")`. Otherwise keep the current fingerprint-based ID.

- [ ] **Step 1: Write the failing tests.**

```python
# tests/test_finance_template.py
def test_template_has_receipt_column():
    # created workbook: January!I3 == "Receipt No"; table "Ledger_January" ref == "A3:I203"

# tests/test_workbook_operations.py (reuse the monkeypatched parse_statement pattern at line 642)
def test_applied_row_stores_receipt_and_snapshot_reads_it(tmp_path, monkeypatch):
    # template workbook; preview + approve + apply one row with receipt "SYN0001";
    # read_snapshot(...).transactions[0].receipt_number == "SYN0001"

def test_same_receipt_same_amount_is_certain_duplicate(tmp_path, monkeypatch):
    # ledger row receipt SYN0001, expense 150; statement row SYN0001, expense 150, other description
    # -> duplicate_candidates[0].evidence == "receipt"

def test_charge_row_with_same_receipt_is_not_duplicate(tmp_path, monkeypatch):
    # ledger: SYN0001 "Pay Bill to SYNTHETIC SHOP" expense 500
    # statement: SYN0001 "Pay Bill Charge" expense 5 -> no duplicate candidates
    # and its Transaction ID differs from the payment's ID

def test_different_receipt_same_day_same_amount_is_not_duplicate(tmp_path, monkeypatch):
    # ledger SYN0001 expense 100 on 2026-01-05; statement SYN0002 expense 100 on 2026-01-05 -> none

def test_transaction_id_is_stable_across_workbook_changes(tmp_path, monkeypatch):
    # preview the same receipt row twice, with a workbook edit in between -> same Transaction ID

def test_workbook_without_receipt_column_writes_nothing_extra(tmp_path, monkeypatch):
    # create_supported_workbook (8 columns); apply one row with a receipt; column I is empty;
    # the existing fuzzy duplicate tests at lines 646-700 still pass unchanged
```

- [ ] **Step 2: Run them.** Run: `.venv/bin/python -m pytest tests/test_finance_template.py tests/test_workbook_operations.py -q`. Expected: the new tests FAIL; the old ones pass.
- [ ] **Step 3: Implement** the template, model, snapshot, writer, duplicate and ID changes listed under Files and Interfaces. `_write_row_values` maps header text in `header_row` to columns and writes only names that are present, and it keeps the Balance formula in column 7. The empty-row search `range(1, 9)` stays as it is.
- [ ] **Step 4: Run the full Python suite.** Run: `.venv/bin/python -m pytest -q`. Expected: all pass. Any fixture that asserts the old 8-column template ref gets updated in this task.
- [ ] **Step 5: Commit.** `git commit -m "feat: store M-Pesa receipt numbers and use them for duplicate checks"`

---

### Task 4: One Python source for trends and periods

**Files:**
- Create: `finance_workflow/trends.py`
- Modify: `finance_workflow/report.py` (use `transaction_period`; delete its inline period fallback)
- Modify: `finance_workflow/sqlite_store.py:418` (store `transaction_period(tx)` instead of `tx.period`)
- Test: `tests/test_trends.py` (new)

**Interfaces:**
- Produces, in `finance_workflow/trends.py`:
  - `transaction_period(tx: LedgerTransaction) -> str | None`: `tx.period`, else `parse_ledger_date(tx.date)` formatted as `YYYY-MM`, else `None`.
  - `@dataclass(frozen=True) MonthTrend(period: str, income_minor: int, expense_minor: int, net_minor: int, savings_rate: float | None, expense_3mo_avg_minor: int | None, expense_mom_change_minor: int | None)`
  - `@dataclass(frozen=True) UnusualExpense(period: str, source_sheet: str, source_row: int, description: str, expense_minor: int, robust_z: float)`
  - `monthly_trends(transactions: Iterable[LedgerTransaction]) -> tuple[MonthTrend, ...]`
  - `unusual_expenses(transactions: Iterable[LedgerTransaction], threshold: float = 3.5, min_rows: int = 5) -> tuple[UnusualExpense, ...]`
  - `filter_transactions(snapshot: WorkbookSnapshot, period: str | None = None, category: str | None = None) -> tuple[LedgerTransaction, ...]`

Rules, matching today's R module except for gap filling:
- Rows with no period are dropped.
- Months run from the first to the last period, and missing months become zero rows.
- `savings_rate = net/income` when income > 0, else `None`.
- The 3-month average is `round(sum of this and the 2 previous months / 3)`, and `None` for the first two months.
- The month-on-month change is `None` for the first month.
- Unusual expenses are computed per month with at least `min_rows` expense rows above 0: `z = 0.6745*(x - median)/MAD`, where MAD is the median absolute deviation (R `mad(constant = 1)`). A month whose MAD is 0 is skipped. Keep rows with `z > threshold`, round `z` to 2 places, and sort by `z` descending.

- [ ] **Step 1: Write the failing tests.** Port each case in `R/tests/testthat/test-trends.R` to Python, using minor units.

```python
def test_monthly_trends_net_savings_avg_change():
    # same rows as the R test: 2026-01..03, income (1000, 0, 2000), expenses (600, 300, 900) KES
    # -> net_minor (40000, -30000, 110000); savings_rate (0.4, None, 0.55);
    #    expense_3mo_avg_minor (None, None, 60000); expense_mom_change_minor (None, -30000, 60000)

def test_monthly_trends_fill_missing_months_with_zero():
    # rows in 2026-01 and 2026-03 only -> periods ("2026-01", "2026-02", "2026-03"); Feb is all zeros

def test_unusual_expenses_flags_outlier_and_skips_thin_or_flat_months():
    # port the R case: six expenses (100, 110, 95, 105, 98, 2000) -> one flag at 200000 minor;
    # a 4-row month and a flat month -> no flags

def test_transaction_period_falls_back_to_date():
    # period None, date "2026-02-03" -> "2026-02"; date "garbage" -> None

def test_money_pulse_and_trends_agree(tmp_path):
    # synthetic workbook with 3 months; for each period, build_money_pulse totals (x100)
    # == the monthly_trends income_minor/expense_minor
```

- [ ] **Step 2: Run them.** Run: `.venv/bin/python -m pytest tests/test_trends.py -q`. Expected: FAIL with `ModuleNotFoundError: finance_workflow.trends`.
- [ ] **Step 3: Implement `trends.py`**, then switch `report.py` and `sqlite_store.py` to `transaction_period`.
- [ ] **Step 4: Run the full Python suite.** Run: `.venv/bin/python -m pytest -q`, plus `tests/test_finance_mcp.py` under `.venv-mcp`. Expected: all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: compute monthly trends and unusual expenses once in Python"`

---

### Task 5: The R dashboard uses the Python trends

**Files:**
- Modify: `R/modules/python_bridge.R` (add `finance_trends(workbook_path, month = NULL, category = NULL)`)
- Modify: `R/modules/trends.R` (replace the base-R computation with converters from the Python result to data frames, with the same column names R shows today, in KES)
- Modify: `R/app.R:224-237, 272-281` (the trend tables and the income/expenses/net tiles use `finance_trends` with the selected month and category; the tiles are sums of the returned monthly totals)
- Test: `R/tests/testthat/test-trends.R` (rewrite), `R/tests/testthat/test-python-bridge.R`

**Interfaces:**
- Consumes: `filter_transactions`, `monthly_trends`, `unusual_expenses` from Task 4.
- Produces: `finance_trends(...)` returns `list(totals = data.frame(month, income, expenses, net, savings_rate, expenses_3mo_avg, expenses_mom_change), unusual = data.frame(month, source_sheet, source_row, description, expenses, robust_z))`, with amounts in KES (`minor / 100`). `"All"` from the UI maps to `NULL`.

- [ ] **Step 1: Write the failing R tests.** Build a synthetic workbook through reticulate with `tests.fixtures.workbooks.create_supported_workbook`, then add rows the same way `test-python-bridge.R` does. Assert that `finance_trends(path)$totals` equals the Python `monthly_trends` values / 100 for the same file, and that `finance_trends(path, category = "Food")` keeps only Food rows.
- [ ] **Step 2: Run them.** Run: `RETICULATE_PYTHON=$(pwd)/.venv/bin/python Rscript -e 'testthat::test_dir("R/tests/testthat")'`. Expected: the new tests FAIL (`could not find function "finance_trends"`).
- [ ] **Step 3: Implement** the bridge function, the converters and the `app.R` wiring. Delete `trend_monthly_totals` and `trend_unusual_expenses` once nothing calls them.
- [ ] **Step 4: Run all R tests.** Expected: all pass.
- [ ] **Step 5: Smoke-test the app.** Start `Rscript R/app.R <synthetic workbook path>` in the background, wait for it to listen, and `curl -s http://127.0.0.1:<port>/`. Expected: HTTP 200 and no R errors in the log. Stop the app.
- [ ] **Step 6: Commit.** `git commit -m "refactor(r): dashboard trends come from finance_workflow.trends"`

---

### Task 6: Trends on the web Analytics page

**Files:**
- Modify: `finance_workflow/api/schemas.py` (`MonthTrendResponse`, `UnusualExpenseResponse`, `TrendsResponse`)
- Modify: `finance_workflow/api/app.py` (`GET /api/v1/analytics/trends` with optional `category: str`)
- Modify: `finance_workflow/api/services.py` (`FinanceApiService.trends(category: str | None) -> TrendsResponse`, using `self.snapshot()`)
- Modify: `finance_workflow/api/openapi.json` (hand-add the path and the three schemas)
- Modify: `web/src/api/types.ts` (regenerate), `web/src/api/client.ts` (`trends(category?: string)`)
- Modify: `web/src/features/analytics/analytics_page.ts` (a "Trends" table and an "Unusual expenses" table)
- Test: `tests/test_api/test_transactions_and_taxonomy.py`, `web/tests/analytics_page.test.ts`

**Interfaces:**
- Consumes: Task 4 functions.
- Produces: `TrendsResponse { months: MonthTrendResponse[]; unusual: UnusualExpenseResponse[] }`, whose fields are the Task 4 dataclass fields with the same names, all amounts in `*_minor` integers.

- [ ] **Step 1: Write the failing tests.**

```python
def test_trends_endpoint_matches_python_trends(tmp_path):
    # GET /api/v1/analytics/trends -> 200; months == [asdict(m) for m in monthly_trends(snapshot.transactions)]
    # and for each month, income_minor/expense_minor == /api/v1/analytics/monthly?period=... totals
```

```ts
it("shows a Trends row per month with KES amounts", ...);    // formatKes(net_minor) visible for each month
it("says when there are no unusual expenses", ...);          // text "No unusual expenses."
it("shows the trends error without hiding the monthly totals", ...); // trends call rejects, monthly still renders
```

- [ ] **Step 2: Run them.** Run: `.venv/bin/python -m pytest tests/test_api -q` and `cd web && npm run test:unit -- analytics_page`. Expected: the new tests FAIL (404 / missing client method).
- [ ] **Step 3: Implement** the endpoint, `openapi.json`, `npm run generate:api-types`, the client method and the page tables. Reuse the page's existing `el` helper, its table markup, and `formatKes`.
- [ ] **Step 4: Run the gates.** Run: `.venv/bin/python -m pytest -q`, then `cd web && npm run check:api-types && npm run typecheck && npm run test:unit && npm run build`. Expected: all pass.
- [ ] **Step 5: Commit.** `git commit -m "feat(web): monthly trends and unusual expenses on Analytics"`

---

### Task 7: Docs

**Files:**
- Modify: `docs/quickstart.md` (§4 says Trends now also appear in the browser Analytics page and are computed by the same Python code; §8 Analytics line), `docs/cheatsheet.md` (matching lines only)
- Modify: `README.md` OpenClaw section: add a "Claude Code" paragraph covering `claude mcp add finance -s user -- <repo>/.venv-mcp/bin/python <repo>/openclaw/finance_mcp_server.py` and a user skill at `~/.claude/skills/money-pulse/SKILL.md`. Note that Claude routes the call through the model, unlike OpenClaw's direct dispatch, and that the OpenClaw registration needs `--connect-timeout 30` because a cold start takes 5–12 s.

- [ ] **Step 1: Edit the docs.**
- [ ] **Step 2: Check.** Run: `grep -n "archive/\|WILLY" README.md docs/*.md`. Expected: no output.
- [ ] **Step 3: Commit.** `git commit -am "docs: trends in web, receipt column, Claude money-pulse setup"`

---

### Task 8: Final gates, then switch the owner's workbook (owner-confirmed)

- [ ] **Step 1: Run all Global Constraints gates.** Expected: all green, including e2e.
- [ ] **Step 2: Confirm with the owner before replacing.** Show the owner `read_snapshot` counts only: row count 0 and the sheet names, which show the old 7-column format. Ask before replacing `data/workbooks/finance.xlsx`. Do not touch `Funds Spreadsheet_UNI.xlsx`.
- [ ] **Step 3: On a yes, the owner runs** `python scripts/create_finance_template.py --replace` and types `REPLACE`. A backup is written under `data/workbooks/backups/`.
- [ ] **Step 4: Verify.** Run `.venv/bin/python -c "from finance_workflow.workbook import read_snapshot as r; s=r('data/workbooks/finance.xlsx'); print(len(s.transactions), len(s.taxonomy_nodes), [i.code for i in s.issues])"`. Expected: `0 <n> []` with n > 0, and `January!I3 == "Receipt No"`.
