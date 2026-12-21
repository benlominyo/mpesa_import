# Audit Remediation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Resolve every finding in the 2026-12-21 Ponytail audit, so the earlier TypeScript/SQLite plan builds on a correct, safe base.

**Architecture:** Fix each defect at its root, in the module that owns it. Each fix comes with a failing test first. Behavior fixes land before the one structural change (splitting `apply_preview`, Task 14), so the split runs against a green suite. Deletions are their own task, so each can be reviewed and reverted alone.

**Tech Stack:** Python 3.10+ (openpyxl, pdfplumber, portalocker, pandas, scikit-learn, FastAPI on Pydantic v1, sqlite3), R (shiny, reticulate, testthat), pytest.

**Spec:** `docs/audits/2026-12-21-ponytail-audit.md`. Finding numbers below (`#N`) refer to it. Unnumbered items are cited by section, for example "Smaller/SQLite".

## Global Constraints

- Tests use synthetic fixtures only (`tests/fixtures/`). Never open `data/workbooks/`, `data/statements/` or `local-data/`.
- No new runtime dependency. Removing one is allowed.
- API env stays on Pydantic `>=1.10,<2`. `mcp` stays in `requirements-openclaw.txt` / `.venv-mcp` only.
- The API stays loopback-only. The single workbook writer stays `finance_workflow.operations.apply_preview`. R never writes the workbook.
- The SQLite index stays rebuildable: a schema bump may drop index tables, but it must never touch the workbook.
- Python test command: `.venv/bin/python -m pytest -q -p no:cacheprovider --ignore=tests/test_finance_mcp.py`. MCP: `.venv-mcp/bin/python -m pytest tests/test_finance_mcp.py -q -p no:cacheprovider`. R: `RETICULATE_PYTHON=$PWD/.venv/bin/python Rscript -e 'testthat::test_dir("R/tests/testthat")'`.
- Baseline before Task 1: Python 188 passed, MCP 4 passed, R 134 passed.
- Commit with `git add <exact paths>`. Never stage the owner's three pre-existing doc edits (see Task 0).
- **Owner decisions assumed by this plan.** Change these here before executing if you disagree:
  - D1: Remove CLI `--apply`. Import writes go through the R dashboard (#17).
  - D2: Delete `unlock.py`. The CLI instead prompts for a PDF password interactively with `getpass` (#18).
  - D3: Delete `render_cluster_diagnostic` and drop `matplotlib` (Smaller/Code that should not exist).
  - D4: Migration keeps each alias's `active` value as given (Migration bullet 2).
  - D5: Migration and `preview_summary_refresh` stay internal. The README says so plainly.

## Review Focus

1. A statement whose page 1 holds a summary table (no transaction header) must not block the import. Expect a `warning` issue, not an `error`. Test: Task 4, `test_unrecognized_table_is_warning_not_error`.
2. A year-month workbook (`2026-Jan` sheets, `create_period_alias_workbook`) must append below its header, like a month-name workbook. Test: Task 3, `test_append_on_period_alias_sheet_lands_below_header`.
3. An existing v2 index file with rows must upgrade to v3 on next use and report `stale`, not crash, and the workbook must stay byte-identical. Test: Task 6, `test_v2_index_upgrades_and_forces_refresh`.
4. CLI preview of an encrypted PDF in a non-interactive run must not prompt or hang. It must print the `password_required` issue and exit 0 (preview only). Test: Task 11, `test_encrypted_pdf_non_interactive_does_not_prompt`.
5. Two applies within one second must keep two distinct backups (Windows-style fast clocks). Test: Task 3, `test_backup_names_are_unique_within_one_second`.

---

### Task 0: Pre-flight

**Files:** none changed.

- [x] **Step 1: Ask the owner to commit or stash the three pre-existing doc edits**

These three files have uncommitted owner edits. Tasks 11 and 15 touch `docs/quickstart.md`.

- `docs/quickstart.md`
- `docs/superpowers/plans/2026-12-20-hierarchical-ledger-categorization-remediation.md`
- `docs/superpowers/plans/2026-12-20-local-typescript-sqlite-review-app.md`

Run `git status --short`. Expected: no `M` lines before you continue.

- [x] **Step 2: Branch and record the baseline**

Run: `git switch -c fix/audit-2026-12-21`, then the three suite commands from Global Constraints.
Expected: 188 / 4 / 134 passed.

---

### Task 1: API — Host check on every request, strict decision contract (#1, API contract)

**Files:**

- Modify: `finance_workflow/api/app.py` (middleware `enforce_local_mutations`, ~L158-181; `transactions` query bound, L198)
- Modify: `finance_workflow/api/schemas.py:102-109` (`AssignmentDecision`)
- Modify: `finance_workflow/api/openapi.json` (AssignmentDecision `maxLength` at ~L342-345; 422 on `getImportPreview`; 400 on `createImportPreview`; `page` maximum)
- Test: `tests/test_api/test_health_and_security.py`, `tests/test_api/test_transactions_and_taxonomy.py`

**Interfaces:**

- Produces: every `/api/` request with a non-loopback Host returns `403 {"code": "host_not_allowed"}`. `page` query bound `le=10000`.

- [x] **Step 1: Write the failing tests**

```python
# tests/test_api/test_health_and_security.py
@pytest.mark.parametrize("path", ["/api/v1/health", "/api/v1/workbook/status",
                                  "/api/v1/transactions", "/api/v1/taxonomy"])
def test_reads_reject_foreign_host(tmp_path, path):
    wb = create_supported_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")
    client = TestClient(create_app(wb, tmp_path / "index.sqlite3"), base_url="http://evil.example:8765")
    response = client.get(path)
    assert response.status_code == 403
    assert response.json()["code"] == "host_not_allowed"

def test_assignment_decision_requires_all_contract_fields():
    with pytest.raises(ValidationError):
        AssignmentDecision(transaction_id="t1", tag_ids=[], owner_approved=True)
    explicit = AssignmentDecision(transaction_id="t1", purpose_leaf_id=None, flow_id=None,
                                  tag_ids=[], merchant_id=None, owner_approved=False, duplicate_decision=None)
    assert explicit.purpose_leaf_id is None

def test_openapi_matches_assignment_decision_bounds():
    spec = json.loads(Path("finance_workflow/api/openapi.json").read_text())
    props = spec["components"]["schemas"]["AssignmentDecision"]["properties"]
    for name in ("purpose_leaf_id", "flow_id", "merchant_id"):
        assert _max_length(props[name]) == 128   # helper walks anyOf/nullable
```

```python
# tests/test_api/test_transactions_and_taxonomy.py
def test_huge_page_number_is_rejected_not_500(tmp_path):
    ...  # refreshed client as in test_transactions_and_taxonomy_use_frozen_contract
    assert client.get("/api/v1/transactions", params={"page": 10**18}).status_code == 422
```

- [x] **Step 2: Run the tests and confirm they fail**

Run: `.venv/bin/python -m pytest tests/test_api -q -p no:cacheprovider`
Expected: 4 health GETs return 200, not 403. The decision model accepts missing fields. `maxLength` is absent. The huge page returns 500.

- [x] **Step 3: Implement the changes**
- In the middleware, run the Host check for every path starting with `/api/`. Keep the Origin check inside the existing `request.method in {...}` branch.
- Give the four Optional `AssignmentDecision` fields `= Field(...)`, so they are required but nullable.
- Add `le=10000` to `page` in `app.py:198`.
- Edit `openapi.json` by hand to add the three `maxLength: 128`, the 422 response on `getImportPreview`, the 400 response on `createImportPreview`, and `maximum: 10000` on `page`.

- [x] **Step 4: Run the tests and confirm they pass**

Run: `.venv/bin/python -m pytest tests/test_api -q -p no:cacheprovider`
Expected: all pass.

- [x] **Step 5: Commit**

```bash
git add finance_workflow/api/app.py finance_workflow/api/schemas.py finance_workflow/api/openapi.json tests/test_api/test_health_and_security.py tests/test_api/test_transactions_and_taxonomy.py
git commit -m "fix(api): check Host on reads, require decision fields, bound page"
```

---

### Task 2: Workbook reader — finite amounts, one header lookup per sheet (#2, #5, Smaller/Writes)

**Files:**

- Modify: `finance_workflow/workbook.py` (`read_snapshot`: `amount()` ~L83-103; `tx_column` L128; `load_workbook` / `close` L51 and L165)
- Test: `tests/test_workbook_schema.py`

**Interfaces:**

- Produces: `read_snapshot` never returns a non-finite amount. A non-finite cell yields `malformed_amount` and `None`.

- [x] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("text", ["nan", "inf", "-Infinity"])
def test_non_finite_amount_text_is_malformed(tmp_path, text):
    wb = create_supported_workbook(tmp_path / "finance.xlsx")
    book = load_workbook(wb); book["January"]["F5"] = text; book.save(wb)
    snap = read_snapshot(wb)
    assert "malformed_amount" in {i.code for i in snap.issues}
    assert all(t.expenses is None or math.isfinite(t.expenses) for t in snap.transactions)

def test_snapshot_of_3000_rows_reads_quickly(tmp_path):
    wb = _ledger_with_rows(tmp_path / "big.xlsx", rows=3000)   # helper appends synthetic rows to January
    started = time.perf_counter(); snap = read_snapshot(wb)
    assert len(snap.transactions) >= 3000
    assert time.perf_counter() - started < 3.0               # was ~7 s before the fix

def test_workbook_is_closed_when_row_parsing_raises(tmp_path, monkeypatch):
    # monkeypatch finance_workflow.workbook.period_for_transaction to raise; spy on Workbook.close
    ...
    assert closed == [True]
```

- [x] **Step 2: Run the tests and confirm they fail**

Run: `.venv/bin/python -m pytest tests/test_workbook_schema.py -q -p no:cacheprovider`
Expected: no `malformed_amount` for `nan`. The read takes more than 3 s. `close` is not called.

- [x] **Step 3: Implement the changes**
- In `amount()`, after the float conversion, treat a value that is not `math.isfinite` like a `ValueError`, so it gets the existing issue and returns `None`.
- Compute `tx_column` once per sheet, before the `source_row` loop.
- Wrap the sheet loop in `try:` / `finally: workbook.close()`.

- [x] **Step 4: Run the tests and confirm they pass**

Run: the Python test command (full suite).
Expected: all pass.

- [x] **Step 5: Commit**

```bash
git add finance_workflow/workbook.py tests/test_workbook_schema.py
git commit -m "fix(workbook): reject non-finite amounts, hoist header lookup, always close"
```

---

### Task 3: Apply path — correct append row, honest result, unique backups, empty edits (#3, #4, #7, Smaller/Writes, Smaller/Code)

**Files:**

- Modify: `finance_workflow/operations.py` (`preview_edits` L55-62; `apply_preview` backup name L642-643, header search L662-675, duplicate Balance formula L691-694, log write L785-797)
- Test: `tests/test_workbook_operations.py`

**Interfaces:**

- Consumes: `inspect_schema(path).header_rows: dict[str, int]` (from `finance_workflow/schema.py`).
- Produces:
  - `apply_preview` returns `ApplyResult(True, ..., issues=(ValidationIssue("audit_log_failed", ..., severity="warning"),))` when only the log write fails.
  - Backups are named `{stem}-%Y%m%d-%H%M%S-%f.xlsx`.
  - `preview_edits` reports `source_row_not_found` for every unmatched edit.
  - `apply_preview` refuses a preview with no `row_proposals` and no `table_proposals` with code `no_changes`.

- [x] **Step 1: Write the failing tests**

```python
def test_append_below_header_when_blank_row_above_title(tmp_path):
    wb = create_supported_workbook(tmp_path / "data/workbooks/finance.xlsx")
    book = load_workbook(wb); book["January"].insert_rows(1); book.save(wb)
    result = apply_preview(wb, _legacy_append_preview(wb, "Probe A"), confirmed=True)
    assert result.success
    assert "Probe A" in [t.description for t in read_snapshot(wb).transactions]

def test_append_on_period_alias_sheet_lands_below_header(tmp_path):      # Review Focus 2
    wb = create_period_alias_workbook(tmp_path / "data/workbooks/finance.xlsx")
    ...  # append to the alias sheet; assert the row is visible to read_snapshot

def test_log_failure_after_replace_reports_success_with_warning(tmp_path):
    wb = create_supported_workbook(tmp_path / "data/workbooks/finance.xlsx")
    (wb.parent.parent / "local-data").write_text("blocks the log folder")
    result = apply_preview(wb, _legacy_append_preview(wb, "Probe B"), confirmed=True)
    assert result.success
    assert [i.code for i in result.issues] == ["audit_log_failed"]

def test_backup_names_are_unique_within_one_second(tmp_path, monkeypatch):  # Review Focus 5
    # freeze datetime.now() to one second; apply twice with fresh previews
    assert len(list((wb.parent / "backups" / wb.stem).glob("*.xlsx"))) == 2

def test_unknown_edit_row_is_reported_and_empty_preview_cannot_apply(tmp_path):
    wb = create_supported_workbook(tmp_path / "data/workbooks/finance.xlsx")
    preview = preview_edits(wb, [LedgerEdit(source_sheet="January", source_row=999, changes={"Description": "x"})])
    assert "source_row_not_found" in {i.code for i in preview.issues}
    empty = ChangePreview(source_fingerprint=workbook_fingerprint(wb))
    result = apply_preview(wb, empty, confirmed=True)
    assert not result.success and result.issues[0].code == "no_changes"
    assert not (wb.parent / "backups").exists()
```

`_legacy_append_preview(wb, description)` is a test helper. It builds the ID-less append `ChangePreview` that `/tmp/mpesa_audit/check_findings.py::append_row` builds.

- [x] **Step 2: Run the tests and confirm they fail**

Run: `.venv/bin/python -m pytest tests/test_workbook_operations.py -q -p no:cacheprovider`
Expected: 5 failures that match the audit symptoms.

- [x] **Step 3: Implement the changes**
- Header: replace the L662-668 search with `inspect_schema(workbook_path).header_rows[proposal.destination_sheet]`. Compute it once, before the loop, under the writer lock.
- Delete the second Balance-formula block (L691-694).
- Backup name: use `%f`.
- Log: move the log write after `os.replace` into its own `try/except OSError`, and return success plus a warning issue.
- In `preview_edits`, replace the silent `continue` at L61-62 with a `source_row_not_found` issue.
- At the top of `apply_preview`, after the confirmation check, return `no_changes` when there are no row or table proposals.

- [x] **Step 4: Run the tests and confirm they pass**

Run: the Python test command.
Expected: all pass. The existing `test_formula_and_validation_survive_append` still passes.

- [x] **Step 5: Commit**

```bash
git add finance_workflow/operations.py tests/test_workbook_operations.py
git commit -m "fix(apply): use schema header row, report log failure as warning, unique backups, refuse empty edits"
```

---

### Task 4: Statement parser — status before amount, multi-page tables, real-PDF test (#9, #10)

**Files:**

- Modify: `finance_workflow/statement.py` (`parse_statement` L156-212)
- Modify: `tests/fixtures/statements.py` (add a real ruled-PDF writer)
- Test: `tests/test_statement.py`

**Interfaces:**

- Produces:
  - `write_ruled_statement_pdf(path: Path, pages: list[list[list[str]]]) -> Path`. Each page is a table: a list of rows of 7 cells. A page whose first row is the header defines the columns.
  - New issue code `unrecognized_table`, severity `"warning"`.

- [x] **Step 1: Add the fixture writer**

Port `/tmp/mpesa_audit/pdf/make_synthetic_statement.py`, a minimal PDF 1.4 writer that draws ruled cell borders and Helvetica text, into `write_ruled_statement_pdf`. Keep it dependency-free.

- [x] **Step 2: Write the failing tests**

```python
HEADER = ["Receipt No.", "Completion Time", "Details", "Transaction Status", "Paid In", "Withdrawn", "Balance"]

def test_failed_row_without_amounts_is_excluded_not_blocking(tmp_path, monkeypatch):
    table = [HEADER, ["S1", "2026-01-05 10:30:00", "Shop", "Completed", "", "125.50", "874.50"],
                     ["S2", "2026-01-06 11:00:00", "Failed Shop", "Failed", "", "", ""]]
    ...  # FakePDF
    assert result.excluded_status_counts == {"Failed": 1}
    assert not [i for i in result.issues if i.severity == "error"]

def test_continuation_page_without_header_reuses_last_header(tmp_path):
    pdf = write_ruled_statement_pdf(tmp_path / "s.pdf", [
        [HEADER, ["S1", "2026-01-05 10:30:00", "Shop", "Completed", "", "125.50", "874.50"]],
        [["S3", "2026-01-07 09:00:00", "Page Two Shop", "Completed", "", "40.00", "834.50"]],
    ])
    result = parse_statement(pdf)                       # real pdfplumber, no monkeypatch
    assert [t.receipt_number for t in result.accepted_transactions] == ["S1", "S3"]

def test_unrecognized_table_is_warning_not_error(tmp_path, monkeypatch):   # Review Focus 1
    # page 1: ["Statement summary", "Total"] table; page 2: header + 1 completed row
    assert {i.code: i.severity for i in result.issues}["unrecognized_table"] == "warning"
    assert len(result.accepted_transactions) == 1
```

`FakePDF` must take a list of pages. Extend the existing class to `FakePDF(pages: list[list[table]])` and keep the old single-page call working.

- [x] **Step 3: Run the tests and confirm they fail**

Run: `.venv/bin/python -m pytest tests/test_statement.py -q -p no:cacheprovider`
Expected: a `missing_amount` error; S3 is missing; no `unrecognized_table` issue.

- [x] **Step 4: Implement the changes**
- Move the status check (L210-212) above the amount check (L202-208).
- Keep `last_columns` across pages. For a table without a header, use `last_columns` when the timestamp cell of its first row parses (`_parse_datetime`) and the row is wide enough. Otherwise add one `unrecognized_table` warning per table that has a non-empty row.

- [x] **Step 5: Run the tests and confirm they pass**

Run: the Python test command.
Expected: all pass.

- [x] **Step 6: Commit**

```bash
git add finance_workflow/statement.py tests/fixtures/statements.py tests/test_statement.py
git commit -m "fix(statement): filter status first, carry header across pages, warn on unknown tables"
```

---

### Task 5: Duplicate detection — paired evidence, indexed by date (#13)

**Files:**

- Modify: `finance_workflow/operations.py` (`preview_import` L167-192)
- Test: `tests/test_workbook_operations.py`

**Interfaces:**

- Produces:
  - A row is a duplicate candidate only when an existing row has the same date and the same casefolded description, or the same date and the same amount within 0.005.
  - The `DuplicateCandidate.evidence` string keeps its format (`"date, description"`, `"date, expense"`, ...).

- [x] **Step 1: Write the failing tests**

```python
def test_same_date_alone_is_not_a_duplicate(tmp_path, monkeypatch):
    # parse_statement monkeypatched to return one completed row dated 2026-01-05,
    # description "New Shop", withdrawn 9.99; fixture already has a 2026-01-05 row with other text/amount
    preview = preview_import(pdf, wb)
    assert preview.duplicate_candidates == ()

@pytest.mark.parametrize("description,withdrawn", [("Synthetic salary", 9.99), ("Other", 1000.0)])
def test_same_date_plus_description_or_amount_is_a_duplicate(tmp_path, monkeypatch, description, withdrawn):
    ...
    assert len(preview.duplicate_candidates) == 1
```

Pick the amounts and descriptions from `create_supported_workbook`'s January rows.

- [x] **Step 2: Run the tests and confirm they fail**

Run: `.venv/bin/python -m pytest tests/test_workbook_operations.py -k duplicate -q -p no:cacheprovider`
Expected: the first test fails.

- [x] **Step 3: Implement the changes**

Before the loop, build `existing_by_date: dict[str, list[LedgerTransaction]]` using the existing date-text logic. Per new row, collect evidence only from same-date rows. Flag a row only when evidence contains `"date"` plus `"description"` or an amount.

- [x] **Step 4: Run the tests and confirm they pass**

Run: the Python test command.
Expected: all pass. The existing duplicate tests still pass, so adjust a fixture only if one relied on date-only evidence, and say so in the commit.

- [x] **Step 5: Commit**

```bash
git add finance_workflow/operations.py tests/test_workbook_operations.py
git commit -m "fix(import): require date plus description or amount for duplicate evidence"
```

---

### Task 6: SQLite index — prefix aliases, pending filter, safe path and reads (#11, #14, Smaller/SQLite)

**Files:**

- Modify: `finance_workflow/sqlite_store.py`:
  - `DEFAULT_SQLITE_PATH` (L17), `SCHEMA_VERSION` (L18)
  - `_connect` (L79-104), `_migrate_v1_to_v2` (L110-168), `initialize_database` (L176-212)
  - CHECK (L267), `cache_status` (L305-325)
  - `query_transactions` (L486-608, pending filter L507-518, reads L522-546)
- Test: `tests/test_sqlite_store.py` (fix L173's `'contains'` to `'prefix'`)

**Interfaces:**

- Produces:
  - `SCHEMA_VERSION = 3`.
  - `DEFAULT_SQLITE_PATH = Path(__file__).resolve().parents[1] / "local-data" / "finance.sqlite3"`.
  - `cache_status` opens read-only. It returns `"missing"` only when the file is absent, and `"stale"` for any other database error.
  - `review_status="pending"` means "no owner-approved Purpose label".

- [x] **Step 1: Write the failing tests**

```python
def test_prefix_alias_refreshes(tmp_path):
    snap = _snapshot_with_alias(tmp_path, match_type="prefix")
    refresh_from_snapshot(tmp_path / "i.sqlite3", snap, "tfp")
    assert cache_status(tmp_path / "i.sqlite3", snap.fingerprint_sha256, "tfp") == "current"

def test_v2_index_upgrades_and_forces_refresh(tmp_path):           # Review Focus 3
    db = _write_v2_index_with_rows(tmp_path / "i.sqlite3")         # build with the v2 DDL copied into the test
    before = workbook_fingerprint(wb)
    initialize_database(db)
    assert cache_status(db, fp, tfp) == "stale"
    assert workbook_fingerprint(wb) == before

def test_pending_filter_includes_unlabelled_rows(tmp_path):
    page = query_transactions(db, TransactionFilters(page=1, page_size=100, review_status="pending", period=None, q=None))
    assert {"tx-unlabelled", "tx-pending"} <= {i["transaction_id"] for i in page.items}

def test_default_path_is_repo_anchored():
    assert DEFAULT_SQLITE_PATH.is_absolute()
    assert DEFAULT_SQLITE_PATH.parent.parent == Path(sqlite_store.__file__).resolve().parents[1]

def test_cache_status_does_not_chmod_and_reports_locked_db_as_stale(tmp_path):
    # hold BEGIN EXCLUSIVE on a second connection; spy os.chmod
    assert cache_status(db, fp, tfp) == "stale" and chmod_calls == []
```

- [x] **Step 2: Run the tests and confirm they fail**

Run: `.venv/bin/python -m pytest tests/test_sqlite_store.py -q -p no:cacheprovider`
Expected: `CHECK constraint failed`, missing unlabelled rows, a relative path, and a chmod call.

- [x] **Step 3: Implement the changes**
- Set the CHECK to `('exact', 'prefix')`.
- Add a v2→v3 migration in `initialize_database`: drop and recreate `merchant_aliases` with the new CHECK, and `DELETE FROM workbook_state`, in one transaction. Also add `DELETE FROM workbook_state` to `_migrate_v1_to_v2`, so labels dropped by its INNER JOIN force a refresh.
- Change the pending filter to `NOT EXISTS (owner-approved purpose label)`.
- In `cache_status`, use `sqlite3.connect(f"file:{path}?mode=ro", uri=True)` with no chmod.
- In `_connect`, re-raise chmod `OSError` when `os.name != "nt"`.
- In `query_transactions`, run the count and item SELECTs inside one `BEGIN` … `COMMIT`.

- [x] **Step 4: Run the tests and confirm they pass**

Run: the Python test command.
Expected: all pass.

- [x] **Step 5: Commit**

```bash
git add finance_workflow/sqlite_store.py tests/test_sqlite_store.py
git commit -m "fix(sqlite): allow prefix aliases (schema v3), fix pending filter, anchor path, read-only status"
```

---

### Task 7: Labels and Excel checks — one leaf rule, real messages, coverage (#12, #16, Excel bullets)

**Files:**

- Modify: `finance_workflow/labels.py` (`_issue` L19-20, leaf check L62)
- Modify: `finance_workflow/taxonomy.py` (`validate_purpose_assignment` leaf check L180)
- Modify: `finance_workflow/excel.py` (`_issue` L18-19, delete the copied label block L22-67 but keep alias checks, coverage L105-108, fingerprint L122)
- Modify: `README.md` (the "For Excel refreshes" paragraph, ~L126: say the refresh is not yet exposed, per D5)
- Test: `tests/test_labels.py`, `tests/test_taxonomy.py`, `tests/test_excel_classification.py`

**Interfaces:**

- Produces: one rule for "leaf": no **active** purpose child, used by `labels.validate_transaction_labels`, `labels.validate_import_assignment` and `taxonomy.validate_purpose_assignment`.

- [x] **Step 1: Write the failing tests**

```python
def test_inactive_child_does_not_make_parent_non_leaf():
    nodes = [TaxonomyNode("food", "purpose", "Food", None, True),
             TaxonomyNode("old", "purpose", "Old", "food", False)]
    assert validate_import_assignment(_approved("food"), nodes, []) == ()
    assert validate_transaction_labels(_snap(nodes, "food"), [_label("food")]) == ()
    assert validate_purpose_assignment(nodes, "food") == ()

def test_label_issue_messages_are_specific():
    issues = validate_transaction_labels(_snap([], None), [_label("missing")])
    assert {i.message for i in issues} >= {"Unknown transaction ID", "Unknown taxonomy label"}

def test_excel_coverage_is_zero_when_only_unknown_refunds(tmp_path):
    # one month, one expense row of -20 with no approved purpose
    assert row["Purpose Coverage"] == 0.0

def test_unknown_label_reported_once(tmp_path):
    preview = preview_summary_refresh(wb_with_unknown_label)
    assert [i.code for i in preview.issues].count("unknown_transaction") == 1
```

- [x] **Step 2: Run the tests and confirm they fail**

Run: `.venv/bin/python -m pytest tests/test_labels.py tests/test_taxonomy.py tests/test_excel_classification.py -q -p no:cacheprovider`
Expected: 4 failures.

- [x] **Step 3: Implement the changes**
- Add `and child.active` to the two leaf checks.
- Pass `message=message` in both `_issue` helpers.
- Coverage is `1.0` only when unknown is `0`.
- Use `snapshot.fingerprint_sha256` at `excel.py:122`.
- Delete the copied label checks in `excel.py`. `read_snapshot` already adds them.

- [x] **Step 4: Run the tests and confirm they pass**

Run: the Python test command.
Expected: all pass. Some existing tests may assert the old fixed text "Label validation failed."; update them to the specific message.

- [x] **Step 5: Commit**

```bash
git add finance_workflow/labels.py finance_workflow/taxonomy.py finance_workflow/excel.py README.md tests/test_labels.py tests/test_taxonomy.py tests/test_excel_classification.py
git commit -m "fix(labels): one active-leaf rule, specific messages, honest Excel coverage"
```

---

### Task 8: Money in cents and analytics correctness (#15, Smaller/Money, Smaller/SQLite analytics items)

**Files:**

- Modify: `finance_workflow/report.py` (sums L70-86)
- Modify: `finance_workflow/analytics.py`:
  - sums L182, L202; non-finite guard in `build_food_share`
  - empty period L204-219
  - cluster members `_period_transactions` L222-226 and feature L347
  - `random_state` L313-315
- Modify: `finance_workflow/classification.py` (`recommend_classification` L665-671; `random_state` L391)
- Modify: `finance_workflow/api/services.py` (cluster_count L468; log swallowed analytics errors L461-472)
- Test: `tests/test_money_pulse.py`, `tests/test_classification_analytics.py`, `tests/test_classification.py`, `tests/test_api/test_transactions_and_taxonomy.py`

**Interfaces:**

- Consumes: `to_minor_units(amount) -> int | None` (`finance_workflow/sqlite_store.py:69`).
- Produces:
  - Report and analytics totals are `minor_total / 100` rounded to 2 decimals.
  - `discover_clusters` uses only rows with `expenses > 0` and no income.
  - `random_state` must be an `int`, else `ValueError`.
  - `recommend_classification` always returns `review_status="pending"`.

- [x] **Step 1: Write the failing tests**

```python
def test_money_pulse_sums_exactly():          # ten 0.10 expenses in one month
    assert report.periods[-1].expense_total == 1.0

def test_food_share_suppresses_non_finite_and_empty(tmp_path):
    assert build_food_share(snap_with_nan, ...).suppressed_reason
    assert build_food_share(snap_empty_period, ...).suppressed_reason == "No ledger rows for this period"

def test_clusters_ignore_income_rows():
    report = discover_clusters(snap_5_expenses_plus_50000_income, period="2026-01", n_clusters=2)
    assert all(d["aggregate_mean"] < 50000 for d in report.aggregate_descriptors)

def test_random_state_must_be_int():
    with pytest.raises(ValueError):
        discover_clusters(snap, period="2026-01", n_clusters=2, random_state=None)

def test_model_recommendation_is_never_owner_approved():
    assert recommend_classification(..., policy=_all_gates_open_policy()).review_status == "pending"

def test_api_cluster_count_is_clusters_found(tmp_path):   # six identical rows, n=2
    assert body["clusters"]["cluster_count"] == 1
```

- [x] **Step 2: Run the tests and confirm they fail**

Run: `.venv/bin/python -m pytest tests/test_money_pulse.py tests/test_classification_analytics.py tests/test_classification.py tests/test_api -q -p no:cacheprovider`
Expected: 6 failures.

- [x] **Step 3: Implement the changes**
- Sum in cents with `to_minor_units` in `report.py` and `analytics.py`.
- Suppress the food share when any amount is non-finite, and when the period has no rows (exact reason text: `"No ledger rows for this period"`).
- Filter cluster members to expense rows and use expenses only. Put the remaining limit in the code: `# shortcut: transfers paid out look like expenses without a flow mapping; pass the API's semantic flow map when clusters drive decisions`.
- Validate `random_state` with `isinstance(x, int) and not isinstance(x, bool)`.
- Make `recommend_classification` return `"pending"` and put the gate outcome in `rationale`.
- In `services.py`: `cluster_count=len(clusters.aggregate_descriptors)`. Log analytics exceptions with `logging.getLogger(__name__).exception(...)`, without the payload, instead of a bare swallow.

- [x] **Step 4: Run the tests and confirm they pass**

Run: the Python test command.
Expected: all pass.

- [x] **Step 5: Commit**

```bash
git add finance_workflow/report.py finance_workflow/analytics.py finance_workflow/classification.py finance_workflow/api/services.py tests/test_money_pulse.py tests/test_classification_analytics.py tests/test_classification.py tests/test_api/test_transactions_and_taxonomy.py
git commit -m "fix(analytics): cent-exact totals, expense-only clusters, true cluster count, pending model output"
```

---

### Task 9: Migration — no silent data loss (Migration bullets 1-5, 9)

**Files:**
- Modify: `finance_workflow/migration.py` (`build_migration_candidate` L427-707: legacy column L518/541/546-547, table name L549, alias active L622-629, labels L631-639, sheet replace L599-629, category filter L667-670)
- Test: `tests/test_migration.py`

**Interfaces:**
- Produces:
  - The legacy column is `max(used header column) + 1`. If that column has values, the build returns `legacy_column_conflict`.
  - Table names come from `re.sub(r"\W", "_", title)`.
  - Alias `active` is written as given (D4).
  - Source labels are kept when no decisions file is given.
  - Replaced registry sheets have no blank-row gaps.

- [ ] **Step 1: Write the failing tests**

```python
def test_notes_in_column_i_survive(tmp_path):        # headers A-G, H blank, I="Notes"
    assert _cell(candidate, "January", "I", 1) == "Notes" and _notes_preserved(candidate)

def test_sheet_name_with_space_builds(tmp_path):      # month sheet "2025 January"
    assert build_migration_candidate(...).issues == ()

def test_active_alias_stays_active_without_decisions(tmp_path):
    assert all(a.active for a in read_snapshot(candidate).merchant_aliases)

def test_source_labels_kept_without_decisions(tmp_path):
    assert read_snapshot(candidate).transaction_labels == read_snapshot(source).transaction_labels

def test_numeric_category_round_trips(tmp_path):      # Category cell = 5
    assert "category_not_in_validation" not in {i.code for i in read_snapshot(candidate).issues}

def test_replaced_registry_has_no_gaps(tmp_path):     # source Merchants 2 rows, new list 1 row
    assert _first_data_row(candidate, "Merchants") == 2 and _max_row(candidate, "Merchants") == 2
```

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `.venv/bin/python -m pytest tests/test_migration.py -q -p no:cacheprovider`
Expected: 6 failures.

- [ ] **Step 3: Implement the changes**

Make the changes listed in Interfaces. Then:
- `str()` the category when collecting the vocabulary, and drop the blanket `category_not_in_validation` filter.
- Call `sheet.delete_rows(2, sheet.max_row)` before rewriting a registry sheet.

- [ ] **Step 4: Run the tests and confirm they pass**

Run: the Python test command.
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add finance_workflow/migration.py tests/test_migration.py
git commit -m "fix(migration): keep notes, labels and alias state; safe table names; no registry gaps"
```

---

### Task 10: Migration — input checks and safe candidate write (Migration bullets 6-11)

**Files:**
- Modify: `finance_workflow/migration.py`:
  - `_normalize_key` L44-47, `stable_migration_transaction_id` docstring L50-59
  - `_read_json_object` L184-191, `build_migration_candidate` L444-453, final write L690-700
  - DataValidation L586-596
- Modify: `mpesa_import.py` (`run_migration_cli`: catch the new error type alongside `ValueError`)
- Test: `tests/test_migration.py`, `tests/test_classification_cli.py`

**Interfaces:**
- Produces:
  - `build_migration_candidate(..., confirmed=...)` writes only when `confirmed is True`.
  - A missing source or missing candidate folder returns `MigrationResult` with issue `missing_path`.
  - JSON nesting errors raise `ValueError`.
  - The candidate is published with `os.link(temp, candidate)` after `fsync`, so an existing file is never overwritten. On a platform without hard links, fall back to `os.replace` after re-checking `exists()`.

- [ ] **Step 1: Write the failing tests**

```python
def test_confirmed_must_be_true(tmp_path):
    assert not build_migration_candidate(src, cand, ..., confirmed="no").candidate_written
    assert not cand.exists()

def test_missing_source_returns_issue(tmp_path):
    assert [i.code for i in build_migration_candidate(tmp_path / "nope.xlsx", cand, ..., confirmed=True).issues] == ["missing_path"]

def test_deep_json_is_value_error(tmp_path):
    p = tmp_path / "t.json"; p.write_text("[" * 200_000)
    with pytest.raises(ValueError):
        load_migration_taxonomy_json(p)

def test_existing_candidate_is_never_overwritten(tmp_path, monkeypatch):
    # create cand between the exists() check and publish (monkeypatch a hook)
    assert cand.read_bytes() == b"owner file"

def test_non_latin_descriptions_get_distinct_keys():
    assert _normalize_key("مطعم") != _normalize_key("")

def test_category_dropdown_shows_error(tmp_path):
    assert all(dv.showErrorMessage for dv in load_workbook(cand)["January"].data_validations.dataValidation)
```

Use the actual field name on `MigrationResult` for "written". Read `finance_workflow/models.py:128` before writing the test.

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `.venv/bin/python -m pytest tests/test_migration.py tests/test_classification_cli.py -q -p no:cacheprovider`
Expected: 6 failures.

- [ ] **Step 3: Implement the changes**

Make the changes listed in Interfaces. Then:
- `_normalize_key` uses `re.sub(r"[\W_]+", "_", value.casefold())`.
- Catch `RecursionError` in `_read_json_object` and re-raise it as `ValueError`.
- Set `showErrorMessage = True`.
- Fix the ID docstring: "IDs depend on the source file's exact bytes; any edit to the source invalidates decision files made from an earlier preview."

- [ ] **Step 4: Run the tests and confirm they pass**

Run: the Python test command.
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add finance_workflow/migration.py mpesa_import.py tests/test_migration.py tests/test_classification_cli.py
git commit -m "fix(migration): strict confirm, path issues, no-overwrite publish, unicode keys"
```

---

### Task 11: CLI — remove dead importer and `--apply`, prompt for PDF password (#17, #18, #20; D1, D2)

**Files:**
- Modify: `mpesa_import.py` (delete L34-432 and the now-unused imports; delete `--apply` and its block L495-527; move `preview_fixture*` / `apply_fixture` out)
- Delete: `unlock.py`
- Modify: `tests/test_import_cli.py` (local fixture helpers; drop `--apply` tests; add the new tests)
- Modify: `README.md` (Use section ~L60-80; repository map), `docs/quickstart.md` (unlock step ~L142), `docs/cheatsheet.md` (any `--apply` / unlock lines)

**Interfaces:**
- Produces: `run_cli(argv, *, interactive: bool | None = None, password_prompt=getpass.getpass) -> int`.
  - It previews only and always returns 0 after rendering, or 2 on bad paths.
  - When `interactive` and the preview has `password_required`, it re-runs `preview_import` with `password_provider=lambda: password_prompt("PDF password: ")`.
  - It never accepts a password argument.

- [ ] **Step 1: Write the failing tests**

```python
def test_apply_flag_is_gone(tmp_path):
    with pytest.raises(SystemExit):
        mpesa_import.run_cli(["--statement", str(pdf), "--workbook", str(wb), "--apply"])

def test_encrypted_pdf_prompts_once_when_interactive(tmp_path, monkeypatch):
    # preview_import monkeypatched: first call -> password_required issue; second call returns preview_fixture
    assert mpesa_import.run_cli([...], interactive=True, password_prompt=lambda _: "pw") == 0
    assert calls == [None, "pw"]

def test_encrypted_pdf_non_interactive_does_not_prompt(tmp_path, monkeypatch):   # Review Focus 4
    assert mpesa_import.run_cli([...], interactive=False, password_prompt=_boom) == 0
    assert "password_required" in capsys.readouterr().out

def test_legacy_writer_is_gone():
    assert not hasattr(mpesa_import, "append_transactions")
```

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `.venv/bin/python -m pytest tests/test_import_cli.py -q -p no:cacheprovider`
Expected: 4 failures.

- [ ] **Step 3: Implement the changes**

Delete the dead block and `--apply`. Add the prompt path. Then delete `unlock.py`, and update the README, quickstart and cheatsheet:
- Imports are previewed in the CLI and applied in the R dashboard.
- Encrypted PDFs prompt for the password interactively, and it is never passed as an argument.

- [ ] **Step 4: Run the tests and confirm they pass**

Run: the Python test command, then `grep -rn "unlock.py\|--apply\|append_transactions" README.md docs/quickstart.md docs/cheatsheet.md mpesa_import.py`.
Expected: all tests pass. The grep finds no stale references, except migration's own `--create`/`--confirm`.

- [ ] **Step 5: Commit**

```bash
git add mpesa_import.py tests/test_import_cli.py README.md docs/quickstart.md docs/cheatsheet.md
git rm unlock.py
git commit -m "refactor(cli): drop dead importer and --apply; prompt for PDF password"
```

---

### Task 12: Dead code and dependency cleanup (Smaller/Code that should not exist, Lean; D3)

**Files:**
- Modify: `finance_workflow/schema.py` (delete the legacy taxonomy block ~L286-345)
- Modify: `finance_workflow/analytics.py` (delete `render_cluster_diagnostic` L387-403 and the `matplotlib` / `io` imports L5, L9-11)
- Modify: `finance_workflow/__init__.py` (drop the export, L3 and L73)
- Modify: `tests/test_classification_analytics.py` (drop the render test, ~L78)
- Modify: `requirements-base.txt` (drop `matplotlib`, move `pytest`), `requirements-api.txt` (move `httpx`)
- Create: `requirements-dev.txt` (`-r requirements.txt`, `pytest>=9.0.0`, `httpx>=0.24,<1`)
- Modify: `.github/workflows/tests.yml` (install `requirements-dev.txt` in the API job; add `pytest` to the MCP job)
- Modify: `README.md` setup (install `requirements-dev.txt` to run tests)

**Interfaces:**
- Produces: `finance_workflow` no longer imports `matplotlib`.

- [ ] **Step 1: Write the failing test**

```python
def test_package_imports_without_matplotlib(monkeypatch):
    monkeypatch.setitem(sys.modules, "matplotlib", None)
    for name in [m for m in sys.modules if m.startswith("finance_workflow")]:
        monkeypatch.delitem(sys.modules, name)
    importlib.import_module("finance_workflow")
```

Put it in `tests/test_classification_analytics.py`.

- [ ] **Step 2: Run the test and confirm it fails**

Run: `.venv/bin/python -m pytest tests/test_classification_analytics.py -q -p no:cacheprovider`
Expected: ImportError.

- [ ] **Step 3: Delete the code and update the requirements and CI as listed**

Before deleting, grep the whole tree for each name. Expect hits only in the files listed above.

- [ ] **Step 4: Run all three suites**

Run: Python, MCP and R commands.
Expected: all pass. The Python count drops by the removed render test.

- [ ] **Step 5: Commit**

```bash
git add finance_workflow/schema.py finance_workflow/analytics.py finance_workflow/__init__.py tests/test_classification_analytics.py requirements-base.txt requirements-api.txt requirements-dev.txt .github/workflows/tests.yml README.md
git commit -m "chore: delete dead schema block and unused chart; drop matplotlib; split dev requirements"
```

---

### Task 13: R dashboard — edits, staging, paths, months (#6, #7 R side, #8, R bullets 1-3, 6)

**Files:**
- Modify: `R/app.R`:
  - path resolver L30-32, workbook input L102
  - statement hash L139-155, staged import L159
  - edit staging L219-227, analytics tryCatch L315-325, L363-366
  - month filter use L378, L386, issue printing L466-476
- Modify: `R/modules/transactions.R:17`, `R/modules/import_review.R:5-10`, `R/modules/dashboard.R:228`, `R/modules/editor.R:29-36`
- Test: `R/tests/testthat/test-reviewed-edits.R`, `R/tests/testthat/test-dashboard.R`, `R/tests/testthat/test-python-bridge.R`

**Interfaces:**
- Produces, as R helpers (pure functions, so they can be tested without Shiny):
  - `resolve_repo_path(path, repo_root)`: moved from app.R L30-32 into `R/modules/python_bridge.R`.
  - `edit_target(sheet, row)`: returns `NULL` when `row` is NA or < 1.
  - `month_key(date)`: returns `"%Y-%m"`.
  - `should_replace_staged(preview)`: returns `isTRUE(preview$preview_ready)`.
  - `preview_error_lines(preview)`: returns a character vector of error issues.

- [ ] **Step 1: Write the failing testthat tests**

```r
test_that("edit targets the chosen sheet and rejects blank rows", {
  expect_null(edit_target("February", NA))
  expect_equal(edit_target("February", 4L)$source_sheet, "February")
})
test_that("month key separates years", {
  expect_false(month_key(as.Date("2025-01-05")) == month_key(as.Date("2026-01-05")))
})
test_that("failed preview does not replace staged work", {
  expect_false(should_replace_staged(list(preview_ready = FALSE)))
})
test_that("error issues are shown even when diff rows exist", {
  expect_match(preview_error_lines(list(rows = list(1), issues = list(list(code = "formula_managed_edit", severity = "error")))), "formula_managed_edit")
})
test_that("relative paths resolve from the repo root", {
  expect_equal(resolve_repo_path("data/workbooks/finance.xlsx", "/repo"), "/repo/data/workbooks/finance.xlsx")
})
test_that("python edit bridge stages a February edit on the fixture", {
  # copy tests/fixtures workbook via reticulate create_supported_workbook into tempdir();
  # python_preview_edits(...) with source_sheet = "February" -> one row proposal on February
})
```

- [ ] **Step 2: Run the tests and confirm they fail**

Run: the R test command.
Expected: the helpers are not found.

- [ ] **Step 3: Implement the changes**
- Add the helpers.
- Add a `selectInput("editSheet", ...)` filled from the snapshot's `source_sheet` values, and use `edit_target`.
- Gate both `stagedPreview(...)` calls with `should_replace_staged`. Otherwise keep the old preview and show its issues.
- Always render `preview_error_lines`.
- Route every typed path through `resolve_repo_path`.
- Hash the statement before calling Python preview.
- Use `month_key` in transactions.R and app.R.
- In analytics `tryCatch`, show `conditionMessage(e)` in the UI notification.
- In `editor.R:29-36`, require `length(rows) > 0`.

- [ ] **Step 4: Run the tests and confirm they pass**

Run: the R test command.
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add R/app.R R/modules R/tests/testthat
git commit -m "fix(r): sheet picker, keep staged work on failed preview, show errors, repo-root paths, year-month keys"
```

---

### Task 14: R dashboard — classification speed, rule alignment, dead code (R bullets 4, 5, 7, 8)

**Files:**
- Modify: `R/modules/classification.R` (`classification_review_rows` L96-214, `resolve_merchant` L150-171, path L23-24, merchant column L189, dead L216-255 and L286-307, confidence/rationale L208-209)
- Modify: `R/modules/dashboard.R` (flows L94-101 and L177-179, purpose path L132, `dashboard_totals` L204-209)
- Modify: `R/modules/python_bridge.R` (delete `plain_classification_snapshot` L1-30)
- Modify: `R/modules/transactions.R` (delete `should_refresh_snapshot` L33-35)
- Modify: `R/app.R` (drop write-only `review_taxonomy_fingerprint` L156 and L199), `R/modules/import_review.R` (drop `decisions_staged` L169)
- Test: `R/tests/testthat/test-classification-review.R`, `R/tests/testthat/test-classification-analytics.R`, `R/tests/testthat/test-dashboard.R`

**Interfaces:**
- Produces:
  - `classification_review_rows(snapshot)` normalizes alias patterns once per call.
  - Its merchant column is renamed `suggested_merchant`.
  - It drops the always-empty `confidence` and `rationale` columns.
  - Nested flows (non-NULL parent) are excluded from analytics flow choices.
  - A blank purpose path segment renders `""` in both modules.

- [ ] **Step 1: Write the failing tests**

```r
test_that("400 rows with 200 aliases build in under 3 seconds", {
  snap <- synthetic_snapshot(rows = 400, aliases = 200)   # helper in the test file
  expect_lt(system.time(classification_review_rows(snap))[["elapsed"]], 3)
})
test_that("nested flow is not offered in analytics", {
  expect_false("flow_child" %in% analytics_flow_choices(snap_with_nested_flow)$id)
})
test_that("merchant column is labelled as a suggestion", {
  expect_true("suggested_merchant" %in% names(classification_review_rows(snap)))
})
test_that("blank purpose segment renders the same in both modules", {
  expect_equal(purpose_path_label(nodes, "leaf"), dashboard_purpose_path(nodes, "leaf"))
})
```

Use the existing exported function names for the path labels. Read classification.R L20-30 and dashboard.R L125-140 and adapt.

- [ ] **Step 2: Run the tests and confirm they fail**

Run: the R test command.
Expected: 4 failures, and the timing test fails at about 28 s.

- [ ] **Step 3: Implement the changes**

Precompute the normalized alias patterns before the row loop. Make the renames and the rule fixes. Delete the dead functions after grepping `R/` and `R/tests/` for each name, and delete their test-only tests.

- [ ] **Step 4: Run the tests and confirm they pass**

Run: the R test command.
Expected: all pass. The count changes by the deleted tests.

- [ ] **Step 5: Commit**

```bash
git add R/modules R/app.R R/tests/testthat
git commit -m "perf(r): normalize aliases once; align flow/path rules with Python; delete dead R code"
```

---

### Task 15: Split `apply_preview` by job (#19)

**Files:**
- Modify: `finance_workflow/operations.py` (`apply_preview` L480-807)
- Test: `tests/test_workbook_operations.py`

**Interfaces:**
- Produces, all private to `operations.py`:
  - `_validate_apply_request(workbook_path: Path, preview: ChangePreview) -> tuple[ApplyResult | None, _ApplyPlan]`
  - `_write_temporary_workbook(workbook_path: Path, preview: ChangePreview, plan: _ApplyPlan, temp_path: Path) -> None`
  - `_validate_swap_and_log(workbook_path: Path, temp_path: Path, plan: _ApplyPlan, backup_path: Path) -> ApplyResult`
- `_ApplyPlan` is a frozen dataclass: `applicable_rows`, `new_labels`, `aliases_to_write`, `expected_aliases`, `header_rows`.
- `apply_preview`'s signature and results are unchanged.

- [ ] **Step 1: Write the failing test**

```python
def test_write_step_can_be_tested_alone(tmp_path):
    wb = create_supported_workbook(tmp_path / "data/workbooks/finance.xlsx")
    preview = _legacy_append_preview(wb, "Split probe")
    blocked, plan = operations._validate_apply_request(wb, preview)
    assert blocked is None
    operations._write_temporary_workbook(wb, preview, plan, tmp_path / "t.xlsx")
    assert "Split probe" in [t.description for t in read_snapshot(tmp_path / "t.xlsx").transactions]
```

- [ ] **Step 2: Run the test and confirm it fails**

Run: `.venv/bin/python -m pytest tests/test_workbook_operations.py -k split -q -p no:cacheprovider`
Expected: `AttributeError`.

- [ ] **Step 3: Move the code into the three functions**

This is a move only: no behavior change, and every error path and message is kept. `apply_preview` keeps the confirmation check, the writer lock, the backup and temp-file lifetimes, and the outer `except`.

- [ ] **Step 4: Run the full Python suite**

Run: the Python test command.
Expected: all pass, with the same count plus 1.

- [ ] **Step 5: Commit**

```bash
git add finance_workflow/operations.py tests/test_workbook_operations.py
git commit -m "refactor(apply): split apply_preview into validate, write and swap steps"
```

---

### Task 16: Final verification and audit close-out

**Files:**
- Modify: `docs/audits/2026-12-21-ponytail-audit.md` (append a "Resolution" section: finding → commit SHA)

- [ ] **Step 1: Run every suite**

Run: the Python, MCP and R commands.
Expected: all pass. Record the counts.

- [ ] **Step 2: Re-run the audit probes against the branch**

Run: `.venv/bin/python -I /tmp/mpesa_audit/check_findings.py`, if it still exists. Its tests now live in the suite.
Expected: B reports `success: True` with an `audit_log_failed` warning; A shows the probe row visible to reads; C shows no NaN and a `malformed_amount` issue; D shows `GET ... 403`.

- [ ] **Step 3: Manual checks the suite cannot cover (owner, on copies only)**
- `curl -s -H "Host: evil.example:8765" "http://127.0.0.1:8765/api/v1/transactions?page_size=5"` → `403`.
- Preview one real statement in the CLI against a copy of the ledger: no blocking issue from failed rows, and all pages present.
- Run `Rscript R/app.R <copy>`: a February edit lands on February, and a blank row is refused.

- [ ] **Step 4: Append the Resolution table to the audit doc and commit**

```bash
git add docs/audits/2026-12-21-ponytail-audit.md
git commit -m "docs(audit): record resolution of 2026-12-21 findings"
```

- [ ] **Step 5: Hand back for the follow-up `/ponytail-audit` run**
