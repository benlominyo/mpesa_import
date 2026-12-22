# Ponytail audit: mpesa_import

Date: 2026-12-21
Scope: whole repo.
Status: report only. No project code was changed.

This file merges two audits of the same repo:

- **A** = last session's audit. It covered the first checks and gave 10 findings.
- **B** = this session's audit. It finished the open checks and gave 20 findings, plus smaller items.

Duplicates are merged. Each finding shows where it came from.

## What this repo does

It is a local personal-finance tool for M-Pesa, the mobile-money service in Kenya. It reads one M-Pesa PDF statement and shows the rows it would add. After you approve, it writes those rows into a local Excel ledger. A local API and an R dashboard sit on top. A read-only tool lets OpenClaw ask for monthly totals.

**Load assumed:** one person on one computer. The ledger holds up to about 5,000 rows (several years of monthly imports). The API runs only when you start it by hand. One import runs at a time.

## How to read the findings

- **Found:** A, B, or both.
- **Checked:**
  - **Reproduced:** a test run showed the problem.
  - **Measured:** the time was measured in a test.
  - **Code read:** the lines were read. Not run.
  - **Review pass:** a separate read-only review reported it. Not re-run. Check before fixing.

## Must fix

**1. Read endpoints skip the Host check, so a web page can read the ledger** (`finance_workflow/api/app.py:158-174`)
- Found: both. Checked: reproduced (test client, not a real browser).
- **What this is:** The local API accepts connections from this computer only. The Host header says which name a request was sent to. A "DNS rebinding" page points its name at 127.0.0.1, so the browser sends its requests to your computer.
- **Problem:** The Host check runs only on POST, PUT, PATCH and DELETE. A GET with `Host: evil.example` returned the ledger (200). The same Host on a POST got 403.
- **Fix:** Run the Host check on every `/api/` request. Keep the Origin check for write methods only. Add a GET test with a foreign Host that expects 403.
- **If we skip it:** Any web page you open while the API runs can read descriptions and amounts.

**2. Text "nan" in an amount cell turns money totals into NaN** (`finance_workflow/workbook.py:92-96`)
- Found: both. Checked: reproduced.
- **What this is:** NaN means "not a number". It is a special float that breaks sums and strict JSON readers.
- **Problem:** `float("nan")` works, so a cell with the text `nan` becomes NaN. Totals become NaN, and no issue is raised. The SQLite index rejects NaN, so the two readers now disagree.
- **Fix:** After the conversion, reject values that are not `math.isfinite`. Return the existing `malformed_amount` issue. About two lines.
- **If we skip it:** One typo in an amount cell breaks the money report, with no warning.

**3. Appended rows can land above the header and disappear** (`finance_workflow/operations.py:662-675`)
- Found: both. Checked: reproduced.
- **What this is:** An import writes new rows below the header of the month sheet. To find the header, the code searches the sheet.
- **Problem:** A blank row counts as a match for the header, because a check over zero cells is always true. In a test with a blank row above the title, the new row landed in row 3, above the real header at row 4. Apply said "Workbook updated successfully", but reads never showed the row.
- **Fix:** Use the header row the reader already finds (`header_rows` from `inspect_schema`), and delete the search. Add a test with a blank row above the title.
- **If we skip it:** An imported row is missing from totals and from the balance column. A retry can add it again.

**4. Apply says it failed after the workbook was already replaced** (`finance_workflow/operations.py:785-807`)
- Found: both. Checked: reproduced.
- **What this is:** After the new workbook is swapped in, the code writes a line to `local-data/import-log.jsonl`.
- **Problem:** If that log write fails, the result says "Original workbook was retained". The workbook had already changed. In a test, the file changed and the new row was in it.
- **Fix:** Put the log write in its own `try` after the swap. If it fails, still return success and add a warning.
- **If we skip it:** You are told nothing changed. A retry then imports the same rows twice.

**5. Every API call re-reads the workbook, and the cost grows fast** (`finance_workflow/workbook.py:128`)
- Found: A. Checked: measured with a profiler.
- **What this is:** Each API call (a page of transactions, status, analytics) reads the whole workbook first.
- **Problem:** The header lookup at line 128 runs once for every ledger row. The profiler puts about 90% of read time on that line. Reads took 1.2 s at 1,000 rows, 4.3 s at 2,000, and 22.8 s at 5,000.
- **Fix:** Move that `next(...)` lookup above the row loop, so it runs once per sheet. The gain comes from the profile. It was not re-measured after a change.
- **If we skip it:** Every page turn slows as the ledger grows. At 5,000 rows, each call takes about 23 seconds.

**6. R dashboard edits always write to January** (`R/app.R:221`)
- Found: B. Checked: code read. Behavior from a review pass on a synthetic workbook.
- **What this is:** The transaction editor stages changes for one sheet.
- **Problem:** The sheet name is fixed to `"January"`. There is no sheet picker. Typing row 4 of February stages a January edit.
- **Fix:** Add a sheet selector, filled from the source sheets in the snapshot.
- **If we skip it:** A change meant for one month lands in another.

**7. An edit with an unknown row applies as success** (`finance_workflow/operations.py:61-62`, `R/app.R:222`)
- Found: B. Checked: code read. Reproduced by a review pass on a scratch copy.
- **What this is:** Preview checks each edit's row against the ledger.
- **Problem:** A row that is not found hits `continue` with no issue. The preview has 0 rows and 0 issues. Apply writes a backup and reports success. A blank row input (NA in R) takes the same path.
- **Fix:** Add a `source_row_not_found` issue in that branch. Block apply when there are no rows. Reject a blank row input in R.
- **If we skip it:** A typo in the row number gives a false success, and a backup is made for nothing.

**8. The R dashboard hides why Apply is blocked, and a bad preview wipes staged work** (`R/app.R:159`, `R/app.R:227`, `R/app.R:466-476`)
- Found: B. Checked: review pass. The lines were not re-read.
- **What this is:** Staged work means decisions and edits waiting for Apply.
- **Problem:** Blocking issues print only when there are no diff rows, so the reason stays hidden. A new preview replaces the staged one even when it is not ready. In a test, 40 staged decisions were lost with no prompt.
- **Fix:** Always print error issues. Replace the staged preview only when it is ready. Otherwise keep the old one and show the issue.
- **If we skip it:** You cannot see why Apply is blocked, and staged decisions vanish without a message.

**9. One failed row with blank amounts blocks the whole statement** (`finance_workflow/statement.py:202-212`)
- Found: B. Checked: reproduced on a synthetic PDF.
- **What this is:** The parser reads each statement row. Rows with status `Failed` should be left out.
- **Problem:** The amount check runs before the status check. A `Failed` row with no amounts raises `missing_amount`, an error that blocks the preview. The status filter never runs.
- **Fix:** Check status first. Leave out non-completed rows before the amount check.
- **If we skip it:** One failed transaction stops a whole statement. Whether real statements contain such rows is not yet tested.

**10. Rows on a page without a repeated header vanish silently** (`finance_workflow/statement.py:161-163`)
- Found: B. Checked: reproduced on a two-page synthetic PDF.
- **What this is:** A statement can run over several pages. The parser finds the transaction header in each table.
- **Problem:** A table with no header is skipped, with no issue. In the test, a completed row on page 2 disappeared, and the preview gave no warning.
- **Fix:** Add an issue for a headerless table that has rows. Or reuse the last header, as the old importer did.
- **If we skip it:** You import an incomplete month, and nothing tells you.

**11. One prefix alias breaks every index refresh** (`finance_workflow/sqlite_store.py:267`)
- Found: B. Checked: the constraint is code read. The refresh failure is from a review pass, not re-run.
- **What this is:** The SQLite index is a local copy of the ledger for fast reads. A CHECK is a database rule on allowed values.
- **Problem:** The rule allows only `exact`, `contains` and `regex`. The code uses `exact` and `prefix` (`finance_workflow/taxonomy.py:16`). Any `prefix` alias makes refresh fail. Reads then return 409 `cache_stale`. Check your Merchant Aliases sheet for prefix rows.
- **Fix:** Change the CHECK to `('exact', 'prefix')`. Bump the schema version and rebuild the alias table. `CREATE IF NOT EXISTS` does not change an existing table. Fix `tests/test_sqlite_store.py:173`, which uses `contains`. Add a refresh test with a prefix alias.
- **If we skip it:** Any workbook with a prefix alias gets no working dashboard.

## Should fix

**12. Import and label checks disagree on whether a Purpose is a leaf** (`finance_workflow/labels.py:109-113` and `finance_workflow/labels.py:62`)
- Found: B. Checked: reproduced for the import and label checks.
- **What this is:** A Purpose must be a leaf. A leaf has no active sub-categories.
- **Problem:** The import check ignores inactive children. The label check counts them. A Food with only an inactive child passes import, then fails the label check. A review pass also saw refresh return 409 for such a Purpose. Not re-run.
- **Fix:** Add `and child.active` at `labels.py:62`.
- **If we skip it:** One old, inactive sub-category can block refresh.

**13. Any same-date row is flagged as a possible duplicate** (`finance_workflow/operations.py:177-178`)
- Found: B. Checked: code read.
- **What this is:** The import warns about rows that may already be in the ledger, and asks for an Import or Skip choice.
- **Problem:** A date match alone counts as evidence. Each new row on a day that already has rows needs a choice. The check also compares every new row with every existing row.
- **Fix:** Count a match only when date and description match, or when date and amount match.
- **If we skip it:** You click through many false prompts, and may click Import on a real duplicate.

**14. The "pending" filter misses unlabelled rows** (`finance_workflow/sqlite_store.py:507-518`)
- Found: B. Checked: review pass. Not re-run.
- **What this is:** The review screen filters rows by review status.
- **Problem:** An unlabelled row shows as pending in the full list, but not when you filter for pending. The full list (line 570) and the filter disagree.
- **Fix:** For `pending`, use `NOT EXISTS` an owner-approved Purpose. This matches the unclassified count at `sqlite_store.py:642`.
- **If we skip it:** Rows that need review stay hidden from the review screen.

**15. Clusters mix income and transfers into "spending", and the cluster count is wrong** (`finance_workflow/analytics.py:222-226`, `:347`; `finance_workflow/api/services.py:468`)
- Found: B. Checked: review pass. Not re-run.
- **What this is:** Clustering groups similar transactions to find spending patterns.
- **Problem:** Only the period is filtered. A test with one 50,000 income row made its own "spending" cluster. The API reports the number of clusters requested, not the number found. Six identical rows with 2 requested gave one cluster, but the API said 2.
- **Fix:** Use only expense rows as members, and use expenses only. Report the number of descriptors found.
- **If we skip it:** Cluster results mislead. The API shows only counts today, which limits the harm.

**16. Label errors all show the same text** (`finance_workflow/labels.py:19-20`)
- Found: B. Checked: code read. `finance_workflow/excel.py:18-19` has the same pattern (review pass).
- **What this is:** `_issue()` builds the error objects that the UI and CLI show.
- **Problem:** It ignores its `message` argument. Every label error reads "Label validation failed."
- **Fix:** Pass `message=message`. Make the same change in `excel.py`.
- **If we skip it:** You cannot tell which problem blocked you.

**17. CLI `--apply` always refuses after you confirm** (`mpesa_import.py:495-527`)
- Found: B. Checked: code read, not run.
- **What this is:** `--apply` asks you to confirm, then writes.
- **Problem:** Import rows arrive with a rule-based classification that is not owner-approved. Apply needs an owner-approved Purpose. The CLI has no way to collect one, so it always refuses. The README says to use the R dashboard for this.
- **Fix:** Remove `--apply` from the CLI and point to the dashboard. Or refuse before the confirmation prompt.
- **If we skip it:** You confirm a write, then get a failure.

**18. unlock.py writes files the importer rejects** (`unlock.py:7-9`)
- Found: both. Checked: code read, not run.
- **What this is:** It removes the password from a protected statement PDF. It is the only documented way to import one, because the CLI cannot take a password.
- **Problem:** It saves the output with no `.pdf` extension. `finance_workflow/statement.py:120` rejects files without one. It imports `pikepdf`, which no requirements file declares. The paths are fixed to one Mac.
- **Fix:** Name the output `*.pdf`. Take the paths as arguments. Declare `pikepdf`, or document it. Or delete the script and keep a private copy outside the repo.
- **If we skip it:** A new setup fails at the import step, and the docs point to one personal path.

**19. One function does five jobs in about 330 lines** (`finance_workflow/operations.py:480-807`)
- Found: A. Checked: code read.
- **What this is:** `apply_preview` is the only function that writes the workbook.
- **Problem:** It checks the preview, prepares classifications, writes rows, validates the new file, swaps it in, and writes the log. Findings 3 and 4 hide in the middle. You can reach them only by running the whole write.
- **Fix:** Split by job, not by length: check the preview, write a temporary workbook, and validate, swap and log. Keep the same arguments and return value. Keep the end-to-end tests.
- **If we skip it:** Each future write fix is risky to make and hard to test alone.

**20. A dead importer in `mpesa_import.py` includes a direct workbook writer** (`mpesa_import.py:34-432`)
- Found: B. Checked: grep. No live caller.
- **What this is:** The CLI now uses `preview_import` and `apply_preview`. The old functions in lines 34-432 are called only by each other.
- **Problem:** `append_transactions` writes the workbook with no lock, no backup and no fingerprint check. It is unused today. It is a bypass for anyone who wires it in.
- **Fix:** Delete lines 34-432. Move the `preview_fixture` helpers (lines 435-448) into the tests that use them.
- **If we skip it:** About 400 lines to read, test and fix, plus an unguarded writer waiting to be called.

## Smaller findings (not numbered)

**Money and totals**
- Report totals add floats (`finance_workflow/report.py:72-86`). The app adds whole cents. Ten 0.10 amounts give 0.9999999999999999 in the report and 10.00 in the app (A; not re-run). `analytics.py:182` and `:202` also sum floats. Fix: sum in cents with `to_minor_units`, and convert only at output.

**Writes and backups**
- Backup names have one-second resolution (`operations.py:642-643`). Two applies in one second overwrite a backup. Fix: add microseconds, or refuse if the file exists.
- A workbook can stay open after a read error (A). The detail was not kept. Re-check.

**SQLite and API**
- The default index path is relative to the current folder (`finance_workflow/sqlite_store.py:17`). Running from another folder creates `local-data/finance.sqlite3` there (review pass). Fix: anchor it to the repo with `Path(__file__).resolve().parents[1]`.
- Huge page numbers crash the transactions query with OverflowError, so the API returns 500 (`sqlite_store.py:493`; `finance_workflow/api/app.py:198` has no upper bound). Fix: clamp the page number.
- Index reads run four separate SELECTs (`sqlite_store.py:522-546`). A refresh between them can mix data. Fix: run them in one transaction. Not reproduced.
- `cache_status` can change file permissions during a read. It returns "missing" on any database error, including a busy lock (`sqlite_store.py:97-104`, `:315-320`).
- Model output can be marked owner-approved (`finance_workflow/classification.py:665-671`). Nothing outside tests calls it today. Fix before anything does: always return "pending".
- The cluster random seed can be None (`analytics.py:313`). Cluster members can then be wrong. Fix: require an int.
- Monthly analytics hides every error as null (`finance_workflow/api/services.py:461-463`, `:470-472`).

**Code that should not exist**
- New rows set the Balance formula twice (`operations.py:686` and `:692-694`). Delete lines 692-694.
- `matplotlib` is needed only by `render_cluster_diagnostic` (`analytics.py:387-403`). No app code calls it. Decide: wire the R app to it, or delete the function and `matplotlib` (`requirements-base.txt:9`).
- A dead legacy block in `finance_workflow/schema.py` (about lines 290-345) hard-codes four record lists as empty. Its loops never run. If someone fills them, `TaxonomyNode(node=...)` raises TypeError. Delete the block.
- `taxonomy_fingerprint` ignores merchants (`finance_workflow/taxonomy.py:185`). Apply re-checks merchants, so it fails closed.

**Migration** (not a supported user command yet; the README says so). Review pass, not re-run.
- "Legacy Category" is written into fixed column I (`finance_workflow/migration.py:518`, `:541`). Notes already in column I are overwritten. Fix: use the next free column, and refuse if it is not empty.
- Alias Active is forced to FALSE unless a decision uses the alias (`migration.py:622-629`). Active aliases from the source switch off. Confirm the intent first.
- Source Transaction Labels are dropped when no decisions file is given (`migration.py:631-639`).
- A sheet name with a space crashes the table build (`migration.py:549`). openpyxl rejects table names with spaces. Fix: `re.sub(r"\W", "_", ...)`.
- A numeric category passes the build, then fails the read (`migration.py:667-670`).
- `confirmed="no"` counts as true for direct callers (`migration.py:448`). A missing source raises instead of returning an issue (`:453`). Very deep nested input raises RecursionError (`:186-188`).
- The candidate path is checked, then overwritten by `os.replace` if a file appears in between (`:444-447`, `:699`). There is no fsync before the swap.
- Excel accepts invalid categories, because the dropdown's error message is off (`:586-596`).
- Replacing rows without deleting old ones leaves blank gaps (`:599-629`).
- `_normalize_key` strips non-ASCII letters, so different non-Latin names group together (`:45-47`).
- Generated IDs hash the whole file, so any byte change changes every ID (`:51`, `:58-59`).

**Excel** (`finance_workflow/excel.py`). Review pass, not re-run.
- Purpose Coverage is 1.0 when net expenses are zero or less (`:105-108`). One refund of -20 gives Unknown -20 and coverage 1.0. Fix: return 1.0 only when Unknown is 0.
- Label checks are copied from `labels.py` (`:22-67`), so one unknown label gives two issues. The copy also lacks the hierarchy checks.
- The file is hashed again after it is read (`:122`). Use the snapshot's fingerprint instead.
- `preview_summary_refresh` has no app caller, but README line 126 describes it. Wire it up or delete it.

**R dashboard** (review pass, not re-run unless noted)
- The month filter keys on month name only, so 2025-Jan and 2026-Jan merge (`R/modules/transactions.R:17`, `R/app.R:378`, `:386`). Fix: key on `%Y-%m`.
- Typed workbook and statement paths resolve from the current folder, not the repo root, as the README says (`R/app.R:102`, `R/modules/import_review.R:5-10`, `R/modules/dashboard.R:228`). Fix: use the resolver at `R/app.R:30-32`.
- The statement hash is taken after parsing, so an edited PDF can pass the check (`R/app.R:139-155`). Hash it first.
- The classification screen re-normalizes every alias pattern for every row (`R/modules/classification.R:150-189`). With 200 rows and 200 aliases it took 14 s. With 400 rows, 28 s. Fix: normalize once, before the loop.
- R and Python apply the same rule in different ways. Nested Flows are accepted in analytics (`R/modules/dashboard.R:94-101`, `:177-179`) but rejected by label validation (`finance_workflow/labels.py:129`). A Merchant column is inferred from live aliases, with no label stored (`R/modules/classification.R:189`). Blank Purpose segments are dropped in one place (`dashboard.R:132`) but kept in another (`classification.R:23-24`).
- Analytics errors are hidden behind tryCatch (`R/app.R:315-325`, `:363-366`).
- Tests miss the bridge. `test-reviewed-edits.R` checks literal lists. No test calls the Python bridge functions. Analytics tests use fake builders.
- Dead R code: `plain_classification_snapshot` (`R/modules/python_bridge.R:1-30`) has no references. Several functions are used only by tests. `review_taxonomy_fingerprint` and `decisions_staged` are written but never read. Fix: delete them.

**API contract** (for the TypeScript step)
- `AssignmentDecision` accepts a missing `purpose_leaf_id`, `flow_id`, `merchant_id` or `duplicate_decision` (`finance_workflow/api/schemas.py:102-109`). The contract (`openapi.json`) and `types.ts` require them. Checked by me: a request without `purpose_leaf_id` was accepted, and the field came back as None. Fix: add `= Field(...)` to those four fields.
- Three fields lack `maxLength` in `openapi.json:342-345`, but the models enforce 128. Review pass, not re-run.
- `types.ts` says it is generated from `openapi.json`. But `web/` has no `package.json`, so there is no regeneration command (review pass). The TypeScript design calls for `openapi-typescript` (`docs/superpowers/specs/2026-12-20-local-typescript-sqlite-review-design.md:99`). That work is planned, not broken.
- Money fields are typed `number` in the TypeScript types. The server sends integers (`StrictInt`). The generator cannot express that.

## Verdict

Not healthy for daily use.

Fix 1, 3 and 4 first. They can expose data, write rows to the wrong place, or report a write as failed when it happened. Then fix 11, which blocks refresh for prefix aliases. Then fix 6 and 7, which send edits to the wrong place or report false success.

## Lean (rough)

- About -650 lines:
  - legacy importer, about 400 (finding 20)
  - dead schema block, about 55
  - unused chart, about 16
  - duplicate helpers, about 75
  - dead R functions, about 100
- -1 dependency possible: `matplotlib`.
- `pytest` and `httpx` are test-only, but they sit in requirements files used at runtime.

## Checks still to run

Run these on a copy of the workbook, never on the real ledger.

1. **DNS rebinding, for real.** Start the API on a copy. Then run:
   `curl -s -H "Host: evil.example:8765" "http://127.0.0.1:8765/api/v1/transactions?page_size=5"`
   Expect 200 now. Expect 403 after fix 1. A real browser test is also still open.
2. **Preview a real statement.** Run `python mpesa_import.py --statement <your.pdf> --workbook <copy of finance.xlsx>` with no `--apply`. Preview writes nothing. Check the blocking issues it reports, especially for failed rows (fix 9) and missing pages (fix 10).
3. **Live R dashboard.** Run `Rscript R/app.R <copy of finance.xlsx>`. Try an edit on a February row. Try a blank row number. Try a typed relative path.
4. **Prefix alias refresh.** Make a copy with one prefix row. Run a refresh. Confirm the CHECK failure, then confirm the fix after it lands.
5. **Read time at 5,000 rows.** Measure again after fix 5.
6. **Classification screen with 200 aliases.** Measure before and after the R fix.
7. **Migration candidate.** Open one in Excel only if you have a test copy. Do not use a candidate as the live ledger.
8. **Workbook left open after a read error.** The detail was lost. Reproduce it or drop the note.
9. **Full suites after fixes:** Python 188 (MCP excluded), MCP 4 (in `.venv-mcp`), R 134.

## Decisions only you can make

- `render_cluster_diagnostic`: wire the R app to it, or delete it and `matplotlib`.
- Migration alias Active: is FALSE-by-default the intent?
- `unlock.py`: fix it, or delete it and keep a private copy outside the repo.
- CLI `--apply`: remove it, or refuse before the prompt?
- Whether migration should ever become a supported command.

## Audit record

- **Python suite:** 188 passed, MCP excluded. Last session: 188 in 34 s. This session: about 48 s.
- **MCP tests:** 4 passed, in `.venv-mcp/` (gitignored). That environment uses Python 3.13 and `pypdfium2` from a wheel. The first run hung for over five minutes with no output. The second run took 18 s. The cause of the hang is not known.
- **R suite:** 134 passed (R 4.6.1, shiny 1.16.0, testthat, reticulate).
- **Web:** no app code and no `package.json`. Only `types.ts` exists. Nothing was run.
- **Read in full by me:** `statement.py`, `workbook.py`, `operations.py`, `labels.py`, `taxonomy.py`, `report.py`, `api/app.py`, `api/services.py`, `api/previews.py`, `mpesa_import.py`, `unlock.py`.
- **Read in full by a review pass:** the R code, the web types, `migration.py`, `excel.py`, `sqlite_store.py`, `analytics.py`, `classification.py`.
- **Not read in full by anyone:** `schema.py`, `template.py`, `categories.py`, `dataframe.py`, `scripts/`, and most test bodies.
- **Data:** the real ledger, the statements and `data/` were not opened. All probes used synthetic workbooks and PDFs.
- **Probe scripts:** `/tmp/mpesa_audit/`, outside the repo. The folder may be cleared on reboot. Copy the scripts into the repo if you want to keep them.

## Repo state

- **Added by the audit:** this file, and `.venv-mcp/` (gitignored).
- **Changed before the audit, not by us:**
  - `docs/quickstart.md`
  - `docs/superpowers/plans/2026-12-20-hierarchical-ledger-categorization-remediation.md`
  - `docs/superpowers/plans/2026-12-20-local-typescript-sqlite-review-app.md`
- **Tracked code:** no changes.

## Resolution

Status as of 2026-12-22, branch `fix/audit-2026-12-21`. Numbers are the findings above. "Fixed" means a test failed before the change and passes after. Items marked open were not changed.

### Must fix

| # | Finding | Status | Commit |
|---|---|---|---|
| 1 | Read endpoints skip Host check | Fixed | `21ac45a` |
| 2 | Text `nan` in amounts becomes NaN | Fixed | `12f71d3` |
| 3 | Appended rows land above the header | Fixed | `4d451d8` |
| 4 | Apply reports failure after the swap (log write) | Fixed, now a warning | `4d451d8` |
| 5 | Every API read re-parses the workbook slowly | Fixed (header lookup hoisted) | `12f71d3` |
| 6 | R edits always write to January | Fixed (sheet picker) | `a641235` |
| 7 | Edit with unknown row applies as success | Fixed (Python and R guards) | `4d451d8`, `a641235` |
| 8 | R hides block reason; bad preview wipes staged work | Fixed | `a641235` |
| 9 | One failed row blocks the whole statement | Fixed | `ca4108d` |
| 10 | Rows on continuation pages vanish silently | Fixed | `ca4108d` |
| 11 | One prefix alias breaks every index refresh | Fixed (index schema v3) | `b15a1cd` |

### Should fix

| # | Finding | Status | Commit |
|---|---|---|---|
| 12 | Import and label checks disagree on the leaf rule | Fixed | `d104be1` |
| 13 | Any same-date row flagged as duplicate | Fixed | `43ca3d4` |
| 14 | "Pending" filter misses unlabelled rows | Fixed | `b15a1cd` |
| 15 | Clusters mix income; cluster count wrong | Fixed | `bee13c8` |
| 16 | Label error messages all identical | Fixed | `d104be1` |
| 17 | CLI `--apply` always refuses after confirm | Fixed (flag removed, D1) | `6f6d679` |
| 18 | `unlock.py` writes files the importer rejects | Fixed (script deleted, D2) | `6f6d679` |
| 19 | `apply_preview` does five jobs | Fixed (split into three steps) | `b94214f` |
| 20 | Dead importer with an unguarded writer | Fixed (deleted) | `6f6d679` |

### Smaller findings

| Finding | Status | Commit |
|---|---|---|
| Report totals add floats | Fixed (cents) | `bee13c8` |
| Backup names have one-second resolution | Fixed (microseconds) | `4d451d8` |
| Workbook can stay open after a read error | **Open.** Detail was lost; not reproduced | — |
| SQLite default path relative to the current folder | Fixed (repo-anchored) | `b15a1cd` |
| Huge page numbers return 500 | Fixed (page capped at 10000) | `21ac45a` |
| Index reads are not one snapshot | Fixed for `query_transactions` only | `b15a1cd` |
| `cache_status` changes permissions; busy lock reads as missing | Fixed (read-only; stale) | `b15a1cd` |
| Model output can be marked owner-approved | Fixed (always pending) | `bee13c8` |
| Cluster random seed not validated | Fixed (must be an int) | `bee13c8` |
| Monthly analytics hides every error | Fixed (errors logged by type) | `bee13c8` |
| Balance formula set twice for new rows | Fixed | `4d451d8` |
| `matplotlib` used only by an unused chart | Fixed (removed) | `052a497` |
| Dead legacy block in `schema.py` | Fixed (removed) | `052a497` |
| `taxonomy_fingerprint` ignores merchants | Not changed. Apply re-checks merchants, so it fails closed | — |
| Migration: "Legacy Category" overwrites column I | Fixed | `de5f60a` |
| Migration: alias Active forced to FALSE | Fixed (D4: kept as given) | `de5f60a` |
| Migration: source labels dropped | Fixed | `de5f60a` |
| Migration: sheet name with a space crashes | Fixed | `de5f60a` |
| Migration: numeric category fails the read | Fixed | `de5f60a` |
| Migration: registry sheets leave blank gaps | Fixed | `de5f60a` |
| Migration: `confirmed="no"` treated as yes | Fixed | `db4a5bb` |
| Migration: missing source raises | Fixed (returns `missing_path`) | `db4a5bb` |
| Migration: deep JSON raises RecursionError | Fixed (raises ValueError) | `db4a5bb` |
| Migration: candidate can be overwritten in a race | Fixed (no-overwrite publish) | `db4a5bb` |
| Migration: non-Latin descriptions collapse | Fixed | `db4a5bb` |
| Migration: dropdown error message off | Fixed | `db4a5bb` |
| Excel: coverage 100% with only unknown refunds | Fixed | `d104be1` |
| Excel: duplicate label checks | Fixed (one validator) | `d104be1` |
| Excel: fingerprint re-hashed after read | Fixed | `d104be1` |
| Excel: `preview_summary_refresh` has no app caller | **Open.** README now says it is not yet exposed | `d104be1` |
| R: month filter merges years | Fixed | `a641235` |
| R: typed paths resolve from the current folder | Fixed (repo root) | `a641235` |
| R: statement hash taken after parsing | Fixed | `a641235` |
| R: classification screen slow (14 s at 200 aliases) | Fixed (under 3 s) | `dc77a3c` |
| R: analytics errors hidden | Fixed (message shown) | `a641235` |
| R: nested Flows offered to analytics | Fixed | `dc77a3c` |
| R: blank purpose segment differs between modules | Fixed | `dc77a3c` |
| R: dead functions and write-only fields | Fixed (removed with their tests) | `dc77a3c` |
| R: tests miss the Python bridge | **Partly fixed.** One bridge test added (February edit) | `a641235` |
| API: `AssignmentDecision` accepts missing fields | Fixed | `21ac45a` |
| API: `openapi.json` missing bounds and codes | Fixed (targeted edits) | `21ac45a` |
| `types.ts` cannot be regenerated (no `web/package.json`) | **Open.** Planned TypeScript work | — |
| TypeScript money fields typed `number`, server sends integers | **Open.** The generator cannot express it | — |
| Dev dependencies in runtime requirements | Fixed (`requirements-dev.txt`) | `052a497` |

### Other changes made along the way

- `.env` and `.env.*` added to `.gitignore` (`66c374b`).
- Unsafe default: an existing SQLite index is now read-only for status checks, and chmod failures raise on POSIX.

### Verification at close-out

- Python suite: 247 passed (MCP excluded). MCP suite: 4 passed. R suite: 152 passed, 0 failed.
- Audit probes: B reports success with an `audit_log_failed` warning; A's appended row is visible to reads; C reports `malformed_amount` with no NaN; D returns 403 for a foreign Host.
- Live check on a synthetic copy: the API returns 200 for loopback and 403 for a foreign Host. The R dashboard serves on `127.0.0.1` only. Both were stopped after the check.
- Not checked: a real browser DNS-rebinding test; a real M-Pesa statement; the R dashboard driven through a browser session; migration opened in Excel.

## Follow-up audit (2026-12-22)

A second pass after the remediation, on branch `fix/audit-followup-2026-12-22`. It found seven items. All are fixed.

| # | Finding | Status | Commit |
|---|---|---|---|
| F1 | A re-imported row was not flagged as a duplicate when ledger dates are text (`01/05/26`) | Fixed: one shared `parse_ledger_date` | `6a50864` |
| F2 | The money report showed 0.00 for text-dated rows. SQLite stored non-ISO `date_iso`. The R month filter was blank | Fixed: report uses the snapshot period; index stores ISO dates (schema v4 forces a rebuild); R uses the period | `6a50864`, `da13a27`, `32d9050` |
| F3 | Speed tests used fixed 3-second limits and failed under load | Fixed: Python checks scaling (ratio under 3); R limit raised to 6 s | `021a0da` |
| F4 | The Python-backed R test always skipped in CI | Fixed: CI sets `RETICULATE_PYTHON`; CI logs show `SKIP 0 \| PASS 154` | `021a0da` |
| F5 | The quickstart still documented the removed `--apply` and a January-only editor | Fixed; the owner's stashed home-path line was removed | `e8612b4` |
| F6 | `preview_summary_refresh` had no app caller | Deleted, with `table_proposals` and `WorkbookTableProposal` (D6) | `1f2f78d` |
| F7 | Stray empty `--port` file in the repo root | Deleted (untracked) | — |

Verification at close-out:
- Suites: Python 249 passed, MCP 4 passed, R 154 passed.
- Probe: re-importing a text-dated row gives 1 duplicate candidate (evidence `date, description, income`). Money pulse reports 10.0 for each month.

Still open from the first audit: the "workbook stays open after a read error" detail was lost and never reproduced; `types.ts` regeneration and TypeScript money typing wait for the TypeScript work.

## TypeScript app v2 (2026-12-22)

The v2 plan (`docs/superpowers/plans/2026-12-22-local-typescript-sqlite-review-app-v2.md`) ran on branch `feat/ts-review-app-v2`. It resolved the ten findings from the re-audit of the v1 plan.

| # | Finding | Status | Commit |
|---|---|---|---|
| R1 | v1 plan recreated existing Task 3 files and described a mutation-only Host check | Fixed in the v2 plan header and Global Constraints | `c0e6a95` |
| R2 | Analytics guessed Flow and Food meanings from display names | Fixed: explicit mapping query parameters; food share says "Mapping required" without one (contract 0.2.0) | `542dfd2` |
| R3 | `types.ts` stale against `openapi.json`; nothing tied `schemas.py` to the contract | Fixed: contract test compares frozen and live models; `types.ts` regenerated and checked in CI with `check:api-types` | `04ff134`, `8cb61a5` |
| R4 | Vite proxy not pinned, so mutations would fail with 403 | Fixed: proxy targets `127.0.0.1`, `changeOrigin: false`, strict port 5173; e2e round-trip returns 200 | `8cb61a5` |
| R5 | v1 Review Focus pinned tests to the wrong tasks | Fixed in the v2 plan's Review Focus | `c0e6a95` |
| R6 | Two suggestion sources: the API read hints from `proposal.classification` | Fixed: `RowProposal.suggestion` and `abstention_reason` are the only source; `classification` holds owner decisions only | `600b882` |
| R7 | `refresh_from_snapshot` defaulted the taxonomy fingerprint to `""` | Fixed: the argument is required | `04ff134` |
| R8 | v1 plan restated the contract in prose that drifted | Fixed: v2 points only to `openapi.json` | `c0e6a95` |
| R9 | `GET /taxonomy` offered nested Flows and Tags that validation rejects | Fixed: root-only choices | `542dfd2` |
| R10 | No ledger-edit endpoint, but v1 implied ledger editing | Resolved by scope: the TypeScript ledger is read-only and links to the R dashboard | `8709fe8` |

Delivered: Vite/TypeScript app (`8cb61a5`), read-only ledger and classification controls (`8709fe8`), import review with confirmed batch decisions and a single-send Apply (`748c23f`), analytics with explicit mapping plus `docs/sql-learning.md` (`7949e61`), and the built UI served from the API origin, with docs (`23c8f8a`).

### Verification at close-out

- Suites: Python 282 passed (MCP excluded), MCP 4 passed, R 160 passed. Web: `check:api-types`, typecheck and build pass; 40 unit tests and 10 Playwright tests passed (Chrome channel on macOS 12, because Playwright ships no Chromium build for it).
- Privacy: no `localStorage`, `sessionStorage`, `indexedDB` or `console.log/info/debug` in `web/src`. The client never logs bodies or query values (unit test).
- Exposure: a foreign Host read and a foreign Origin write get 403 through the API origin (Python) and through the dev proxy (Playwright).
- Excel bytes: preview, staging a duplicate Skip, a cache-refresh failure and a stale apply leave the workbook bytes unchanged. A cancelled Apply dialog changes nothing (Playwright). Only a confirmed apply changes the bytes.
- Both UIs: the R dashboard starts on a synthetic workbook and its suite passes. The TypeScript app's refresh, browse, preview, explicit and batch approval, Import/Skip, apply, analytics and stale recovery are covered by unit and e2e tests.
- Not checked: a real M-Pesa statement; the app driven on Windows; the `web` CI job's Playwright step since the final push.
