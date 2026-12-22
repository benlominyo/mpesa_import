# Retire R Editing, Keep R Analytics: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move the last editing job, ledger fact edits, into the web app, strip every editing path out of R/Shiny, and add base-R trend analytics.

**Architecture:**
- Field edits join the existing stateless `POST /api/v1/ledger/changes` (`check` | `apply`) and go through the same guarded write as label changes.
- The Ledger page gets a per-row inline edit form using the Organize check→apply pattern.
- R keeps only read-only analytics plus a new base-R Trends section, and a test guards that R has no write path.

**Tech Stack:** Python 3.10+, openpyxl, FastAPI + Pydantic v1; framework-free TypeScript, Vitest + jsdom, Playwright; R + Shiny + testthat + reticulate (no new R packages).

**Spec:** `docs/superpowers/specs/2026-12-23-retire-r-editing-design.md` (E1–E4). Branch base: `feat/classification-entry` (PR #21). Copy this plan and its spec onto the new branch before Task 1.

## Global Constraints

**Write path and Excel**
- `finance_workflow` stays the only workbook writer. No write may bypass the fingerprint check, `writer_lock`, Excel lock re-check, backup, temporary-workbook round-trip validation and `os.replace`.
- Excel is canonical. Do not drop or reorder columns, sheets, tables, formulas or validations. Balance stays formula-managed.

**Field edits**
- Editable fields are exactly Date, Description, Income and Expenses. Category is not editable.
- At most 5000 `field_edits` per request.
- Amounts are integer KES minor units at the API: `0 ≤ x ≤ 10**12`, and income and expense cannot both be empty.
- Descriptions are trimmed and 1–1000 chars, with no control characters and no leading `=`.
- A date edit must stay inside its row's sheet period (`schema.period_for_transaction`).

**Contract**
- `finance_workflow/api/openapi.json` is edited by hand.
- Bump `info.version` and `API_VERSION` together to `0.4.0`.
- `web/src/api/types.ts` comes only from `npm run generate:api-types`.

**Privacy and tests**
- Issue messages come from a fixed table keyed by code. Never put descriptions, names or amounts in messages, logs or console output. No browser storage of finance data.
- Tests use synthetic workbooks only. Never open `data/workbooks/*.xlsx`.

**R**
- R uses base R and `stats` only, with no new packages. R never calls a Python write or preview entry point.

**Commands**
- Python: `.venv/bin/python -m pytest`
- Web: run in `web/`; e2e as `PLAYWRIGHT_CHANNEL=chrome npm run test:e2e`, with port 5173 free.
- R: `RETICULATE_PYTHON=$PWD/.venv/bin/python Rscript -e 'testthat::test_dir("R/tests/testthat")'`

## Review Focus

1. **Edit a legacy row (no Transaction ID) by its `Sheet:row` key.** The edit applies to exactly that row and no other. Owner: Task 1.
2. **Change a date to another month.** Expect `date_outside_sheet_period`, no write, and the form keeps the owner's typed values. Owners: Tasks 1 and 3.
3. **Type a description starting with `=`.** Expect `invalid_description`. The cell must never become a formula. Owner: Task 1.
4. **Edit amounts on a row, then check that every later row's Balance still recomputes.** The formula cells stay formulas, and no other row's values change. Owner: Task 1.
5. **Open the R dashboard after this change.** Analytics, totals and the ledger table still work, and no control can stage or apply anything. Owner: Task 4.

---

### Task 1: Field edits in the ledger change domain

**Files:**
- Modify: `finance_workflow/label_changes.py` (add field edits to `LabelChangeSet`, `_evaluate`, the write and verify steps)
- Modify: `finance_workflow/operations.py` (extract the row-value writer used by `_write_temporary_workbook` so both paths share it)
- Test: `tests/test_ledger_field_edits.py`

**Interfaces:**
- Consumes: `guarded_write.guarded_workbook_write`, `read_snapshot`, `schema.period_for_transaction`, `schema.parse_ledger_date`, `sqlite_store.to_minor_units`.
- Produces:
  - `@dataclass(frozen=True) class FieldEdit: transaction_id: str; date: date; description: str; income_minor: int | None; expense_minor: int | None`
  - `LabelChangeSet` gains `field_edits: tuple[FieldEdit, ...] = ()`. It keeps its name, and existing callers are unchanged.
  - `MAX_FIELD_EDITS = 5000`
  - `resolve_ledger_row(snapshot, key: str) -> LedgerTransaction | None`: exact Transaction ID match first, otherwise a `"<sheet>:<row>"` key, the same form as `sqlite_store._tx_id`, for a row whose ID is empty.
  - New issue codes, each with a fixed message: `no_field_change`, `date_outside_sheet_period`, `invalid_description`, `invalid_amount`, `edit_conflict`. Reused codes: `unknown_transaction`, `duplicate_change`, `too_many_changes`, `stale_change`.
  - `no_changes` now fires only when labels, additions and field edits are all empty.
  - `operations._write_row_values(sheet, target_row: int, after: Mapping[str, object]) -> None`. It is the existing per-row cell write and Balance-formula rewrite, lifted out of `_write_temporary_workbook` unchanged.

Approach:
- `_evaluate` validates each field edit and builds `after` from the current row values plus the changes. Money goes `Decimal(minor) / 100` into the cell value, and the date is written as `datetime`.
- The write step calls `_write_row_values` for each edited row after the label and additions writes.
- `verify` re-reads the temp workbook and requires each edited row's Date, Description, Income and Expenses to equal the expected values. Unedited rows must keep identical values.

- [ ] **Step 1: Write failing tests**

```python
def test_edit_description_and_amount_applies_to_that_row_only(tmp_path): ...
    # apply; read_snapshot shows new description and expenses == 12.5 for the target; every other row identical; Balance cell still starts with "="
def test_edit_legacy_row_by_sheet_row_key(tmp_path): ...        # row without Transaction ID, key "January:5"
def test_date_outside_sheet_period_rejected(tmp_path): ...      # "date_outside_sheet_period", fingerprint unchanged
@pytest.mark.parametrize("text", ["", "   ", "=1+1", "a\x00b", "x" * 1001])
def test_invalid_description_rejected(tmp_path, text): ...      # "invalid_description"
@pytest.mark.parametrize("income,expense", [(-1, None), (None, None), (10**12 + 1, None)])
def test_invalid_amount_rejected(tmp_path, income, expense): ...
def test_no_field_change_and_duplicate(tmp_path): ...           # "no_field_change", "duplicate_change"
def test_description_edit_plus_merchant_conflicts(tmp_path): ... # "edit_conflict"
def test_field_edit_and_label_change_in_one_write(tmp_path): ...
def test_check_writes_nothing(tmp_path): ...
```

- [ ] **Step 2: Run them and confirm they fail**

Run: `.venv/bin/python -m pytest tests/test_ledger_field_edits.py -q`
Expected: FAIL (ImportError on `FieldEdit`).

- [ ] **Step 3: Implement `FieldEdit`, `resolve_ledger_row`, the `_evaluate` and write/verify additions, and `_write_row_values`**

- [ ] **Step 4: Run the new tests plus the existing write regressions**

Run: `.venv/bin/python -m pytest tests/test_ledger_field_edits.py tests/test_label_changes.py tests/test_workbook_operations.py tests/test_guarded_write.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add finance_workflow/label_changes.py finance_workflow/operations.py tests/test_ledger_field_edits.py
git commit -m "feat(ledger): edit date, description and amounts through the guarded writer"
```

### Task 2: `field_edits` on the API contract

**Files:**
- Modify: `finance_workflow/api/schemas.py`, `services.py`, `openapi.json`, `finance_workflow/api/__init__.py`
- Modify: `web/src/api/types.ts` (generated only)
- Test: `tests/test_api/test_ledger_changes.py`, `tests/test_api/test_health_and_security.py` (version `0.4.0`)

**Interfaces:**
- Consumes: Task 1's `FieldEdit` and `LabelChangeSet.field_edits`.
- Produces:
  - `FieldEditIn(ApiModel)`:
    - `transaction_id: constr(min_length=1, max_length=128)`
    - `date_iso: constr(regex=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")`
    - `description: constr(min_length=1, max_length=1000)`
    - `income_minor: Optional[conint(ge=0, le=10**12)] = Field(...)`
    - `expense_minor: Optional[conint(ge=0, le=10**12)] = Field(...)`
  - `LedgerChangeRequest.field_edits: List[FieldEditIn] = Field(default_factory=list, max_items=5000)`. It is optional, so existing clients keep working.
  - `_LEDGER_MESSAGES` gains one fixed sentence for each Task 1 code.
  - An unparseable `date_iso` (for example `2026-02-30`) returns 422 `invalid_request`.
  - `affected_transaction_count` counts distinct IDs across `label_changes` and `field_edits`.

- [ ] **Step 1: Write failing API tests.** Use `TestClient`, with `headers={"origin": "http://testserver"}` on mutations.

```python
def test_check_then_apply_field_edit_refreshes_index(tmp_path): ...    # GET /transactions shows new description, expense_minor
def test_field_edit_out_of_period_is_a_check_issue(tmp_path): ...      # 200, can_apply False, code "date_outside_sheet_period"
def test_field_edit_response_has_no_private_text(tmp_path): ...       # submitted description absent from body
def test_request_without_field_edits_still_valid(tmp_path): ...
```

- [ ] **Step 2: Run them and confirm they fail**

Run: `.venv/bin/python -m pytest tests/test_api/test_ledger_changes.py -q`
Expected: the new tests FAIL.

- [ ] **Step 3: Implement the request mapping, edit `openapi.json` (the new schema, the field and version `0.4.0`), then regenerate types**

Run: `cd web && npm run generate:api-types`

- [ ] **Step 4: Run the API suite and typecheck**

Run: `.venv/bin/python -m pytest tests/test_api -q && (cd web && npm run typecheck)`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add finance_workflow/api tests/test_api web/src/api/types.ts
git commit -m "feat(api): accept ledger field edits on the change endpoint"
```

### Task 3: Ledger page inline edit

**Files:**
- Create: `web/src/features/ledger/ledger_edit_state.ts`, `web/src/features/ledger/ledger_edit_form.ts`
- Modify: `web/src/features/ledger/ledger_table.ts` (one Edit button per row), `web/src/features/ledger/ledger_page.ts` (mount the form; replace the note), `web/src/format/money.ts` (add a parser)
- Test: `web/tests/ledger_edit_state.test.ts`, `web/tests/money.test.ts`, `web/e2e/ledger.spec.ts`

**Interfaces:**
- Consumes: `apiClient.ledgerChanges`, `appStore` status (`fingerprint`, `taxonomy_fingerprint`), `TransactionRow` (`transaction_id`, `date_iso`, `description`, `income_minor`, `expense_minor`), and the generated `FieldEditIn`.
- Produces:
  - `parseKesToMinor(text: string): number | null | "invalid"`. Empty text returns `null`. Accepted forms are `1,234.50`, `1234.5` and `1234`, with at most 2 decimals and no sign. Use integer string math only, never `parseFloat` multiplication.
  - `interface EditValues { dateIso: string; description: string; income: string; expense: string }`
  - `createEditState(row: TransactionRow, status: WorkbookStatus)`
  - `buildFieldEditRequest(state, mode: "check" | "apply"): LedgerChangeRequest`, which sends `new_entries: []`, `label_changes: []` and one `field_edits` item.
  - `canApply(state)`, which uses the same signature invariant as Organize: Apply sends exactly what the last clean Check validated, and any input change clears the check.
- Page behaviour:
  - **Edit button:** one per row, labelled `Edit <date> row`, with no description in the label. It opens the form below that row.
  - **Lock:** only one form is open at a time, and the form is locked while a request is in flight.
  - **Errors:** 409 `stale_change`, `workbook_locked` and `unsupported_feature` show the server message and keep the inputs.
  - **Success:** shows "Row updated.", closes the form, reloads the page of rows and refreshes the status.
  - **Ledger note text:** "Edit a row's date, description or amounts with its Edit button. Set Purpose, Flow, Merchant or Tags on the Organize page. The R dashboard shows analytics only."

- [ ] **Step 1: Write failing tests.** Cover:
  - `parseKesToMinor` cases: `"1,234.50"` gives `123450`; `"0"` gives `0`; `""` gives `null`; `"1.234"`, `"-5"` and `"abc"` give `"invalid"`.
  - The request shape.
  - Check invalidation on any input change.
  - An invalid amount blocks Check.

  Write an e2e test that opens Edit on a fixture row, changes the description and expense, then runs Check and Apply, and finally sees the new values in the table. A second e2e test enters a date in another month and sees the period message with the inputs kept.
- [ ] **Step 2: Run them and confirm they fail**

Run: `cd web && npx vitest run tests/ledger_edit_state.test.ts tests/money.test.ts`
Expected: FAIL.

- [ ] **Step 3: Implement the state, form, table button and page wiring**

- [ ] **Step 4: Run the full web gate**

Run: `cd web && npm run typecheck && npm run test:unit && npm run build && PLAYWRIGHT_CHANNEL=chrome npm run test:e2e`
Expected: all pass, with no server left running.

- [ ] **Step 5: Commit**

```bash
git add web
git commit -m "feat(web): edit ledger rows in place with check and apply"
```

### Task 4: R becomes read-only

**Files:**
- Delete: `R/modules/editor.R`, `R/modules/import_review.R`, `R/modules/classification.R`, `R/tests/testthat/test-reviewed-edits.R`, `R/tests/testthat/test-classification-review.R`
- Modify:
  - `R/app.R`: remove the statement, decision, edit and apply inputs; the import review UI; the classification review table; the change preview and apply result; their observers and reactives; and `editSheet`.
  - `R/tests/testthat/test-python-bridge.R`: delete the three tests that use removed functions ("every R decision is converted…", "python edit bridge previews…", "bridge maps a row suggestion…").
  - `R/tests/testthat/test-dashboard.R`: drop `source("../../modules/classification.R")`. Rewrite "blank purpose segment…" to assert only `.analytics_purpose_path`, using a local `nodes` list.
  - `R/modules/dashboard.R:135`: change the comment so it no longer refers to `classification_node_path`.
- Create: `R/tests/testthat/test-read-only.R`

**Interfaces:**
- Produces: R sources that define `run_finance_app` and the analytics, totals and ledger outputs only.
- The sidebar keeps the workbook path, refresh, month and category filters, and the analytics controls.
- The main panel keeps quality warnings, classification analytics (food share and clusters, with drill-down), income/expenses/net, and the ledger table.

- [ ] **Step 1: Write the failing guard test** in `test-read-only.R`

```r
test_that("R app has no workbook write or preview path", {
  sources <- c("../../app.R", list.files("../../modules", full.names = TRUE, pattern = "\\.R$"))
  text <- paste(unlist(lapply(sources, readLines, warn = FALSE)), collapse = "\n")
  for (name in c("apply_preview", "preview_edits", "preview_import", "resolve_import_decisions",
                 "applyChange", "stageEdit", "stageImport", "confirmApply")) {
    expect_false(grepl(name, text, fixed = TRUE), info = name)
  }
})
test_that("app script parses and defines run_finance_app", {
  exprs <- parse("../../app.R")
  expect_true(any(vapply(exprs, function(e) identical(as.character(e)[2], "run_finance_app"), logical(1))))
})
```

- [ ] **Step 2: Run it and confirm it fails**

Run: the R command from Global Constraints.
Expected: FAIL, naming `apply_preview` and others.

- [ ] **Step 3: Delete and strip the files listed above**

- [ ] **Step 4: Run the R suite, then smoke-start the app**

Run: the R command from Global Constraints.
Expected: `FAIL 0`.

Then run:

```bash
RETICULATE_PYTHON=$PWD/.venv/bin/python Rscript -e 'source("R/app.R"); app <- run_finance_app(); stopifnot(inherits(app, "shiny.appobj"))'
```

Expected: exit 0, and nothing is left listening on 7878.

- [ ] **Step 5: Commit**

```bash
git add -A R
git commit -m "refactor(r): retire editing; the dashboard is read-only analytics"
```

### Task 5: Base-R Trends

**Files:**
- Create: `R/modules/trends.R`, `R/tests/testthat/test-trends.R`
- Modify: `R/app.R` (source `trends.R`; add a "Trends" section with two tables that follow the month and category filters)

**Interfaces:**
- Consumes: `normalize_ledger_rows(snapshot)` columns `month`, `income`, `expenses`, `description`, `source_sheet`, `source_row`.
- Produces:
  - `trend_monthly_totals(rows) -> data.frame(month, income, expenses, net, savings_rate, expenses_3mo_avg, expenses_mom_change)`
    - Rows are sorted by month and the blank month is dropped. NA amounts count as 0.
    - `savings_rate` is `net / income`, or `NA` when income is 0.
    - `expenses_3mo_avg` uses `stats::filter(x, rep(1/3, 3), sides = 1)`, so it is NA for the first two months.
    - `expenses_mom_change` is `expenses - lag(expenses)`, NA for the first month.
  - `trend_unusual_expenses(rows, threshold = 3.5, min_rows = 5) -> data.frame(month, source_sheet, source_row, description, expenses, robust_z)`
    - Per month: `z = 0.6745 * (x - median(x)) / mad(x, constant = 1)` over expense rows with `expenses > 0`.
    - Skip a month with fewer than `min_rows` rows or `mad == 0`.
    - Keep `z > threshold`, sorted by `robust_z` descending.

- [ ] **Step 1: Write failing tests** with synthetic rows

```r
test_that("monthly totals compute net, savings rate, 3-month average and change", {
  # 3 months: income 1000/0/2000, expenses 600/300/900 -> savings_rate c(0.4, NA, 0.55); avg NA,NA,600; change NA,-300,600
})
test_that("unusual expenses flag a clear outlier and skip thin or flat months", {
  # month A: 6 rows 100,110,95,105,98,2000 -> only 2000 flagged; month B: 4 rows -> none; month C: 6 equal rows -> none
})
test_that("empty input returns empty frames with the documented columns", { ... })
```

- [ ] **Step 2: Run them and confirm they fail**

Run: the R command from Global Constraints.
Expected: FAIL, `could not find function "trend_monthly_totals"`.

- [ ] **Step 3: Implement `trends.R` and the app section**

Use `shiny::tableOutput("trendTotals")` and `shiny::tableOutput("trendUnusual")`, with the help text "Unusual = far above the month's typical expense (robust z-score over 3.5)."

- [ ] **Step 4: Run the R suite and the smoke start from Task 4**

Expected: `FAIL 0`, then exit 0.

- [ ] **Step 5: Commit**

```bash
git add R
git commit -m "feat(r): monthly trends and unusual-expense flags in base R"
```

### Task 6: Docs, project rules and the integration gate

**Files:**
- Modify: `README.md`, `docs/quickstart.md`, `docs/cheatsheet.md`, `AGENTS.md`

Changes:
- Replace every "edit rows / apply imports in the R dashboard" instruction with the web flows.
- Describe the R dashboard as read-only analytics, including Trends.
- In `AGENTS.md` "Product and architecture", replace the current-runtime sentence with: "Python owns statement parsing, validation, previews, and guarded Excel writes. The TypeScript web app (via the local Python API) is the only editing surface. The R/Shiny dashboard is read-only analytics and binds to `127.0.0.1`." Leave the rest of `AGENTS.md` unchanged.

- [ ] **Step 1: Write the docs.** Use no real descriptions or amounts.
- [ ] **Step 2: Check that no stale R-editing instruction remains**

Run: `grep -rniE "edit (rows|a row)[^.]*R dashboard|apply[^.]*R dashboard|R dashboard[^.]*(stage|apply|edit)" README.md docs/quickstart.md docs/cheatsheet.md AGENTS.md`
Expected: no output.

- [ ] **Step 3: Run the full gate**

Run: `.venv/bin/python -m pytest -q && (cd web && npm run check:api-types && npm run build && npm run test:unit && PLAYWRIGHT_CHANNEL=chrome npm run test:e2e)`, then the R command.
Expected: all pass, with no diff from `check:api-types` and `FAIL 0` from R.

- [ ] **Step 4: Commit**

```bash
git add README.md docs AGENTS.md
git commit -m "docs: web app edits, R dashboard is read-only analytics"
```

## Stop conditions

- **Balance formulas:** a field edit cannot keep Balance formulas or the other rows intact, i.e. the Task 1 round-trip or `tests/test_api/test_excel_preservation.py` fails. Stop, and do not write Balance values directly.
- **R analytics need classification.R:** removing `classification.R` breaks an analytics function. Stop and report it; do not copy the function into `dashboard.R` without a ruling.
- **Shiny won't load:** Shiny or reticulate is missing, so the R smoke start can't run. Report the exact error and do not install packages.
