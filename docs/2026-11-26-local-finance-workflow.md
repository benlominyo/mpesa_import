# Local Finance Workflow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development` (recommended) or `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the user's local `.xlsx` workbook the authoritative finance ledger, support reviewed M-Pesa PDF imports, and provide a local R interface for analysis and user-approved workbook edits.

**Architecture:** A shared Python package owns statement parsing, workbook inspection, change previews, backups, validation, locking, and all `.xlsx` writes. The `mpesa_import.py` CLI and local R Shiny app use that package (the app through `reticulate`); neither interface writes independently. The R app provides analysis plus staged transaction/import edits. Every write is an explicit preview → approval → backup → conflict check → atomic commit flow; unsupported workbook features or ambiguous inputs fail closed.

**Tech Stack:** Python 3, the repository's existing PDF parsing dependency, `openpyxl` only after preservation tests pass, `pytest`; R Shiny, `reticulate`, and `testthat`. Keep existing repository conventions and dependency versions where possible. Do not add a second `.xlsx` writer.

**Baseline:** This completed workflow plan records the baseline decisions; no separate spec file is present or needed. The owner's clarification is that the R interface must allow user-reviewed edits (not be read-only) and that implementation must preserve explicit approval, local privacy, and no-silent-change safeguards.

## Global Constraints

- Treat the local `.xlsx` as the canonical record; Google Sheets and copy/paste are not part of the production workflow.
- Production import accepts only the specific M-Pesa PDF selected by the user; it must not scan a directory for PDFs.
- Require explicit human review before categorization or financial data is changed. R edits are supported, but suggestions are not approval and no edit is applied silently.
- Keep statements, workbook data, analysis, previews, logs, and backups local and private by default; do not commit real financial data or derived transaction-level data.
- Sequential use from Excel, the CLI, and R is supported. Close the workbook in Excel before applying a CLI or R change; simultaneous Excel/OneDrive coauthoring with app or CLI writes is not supported. A write must fail safely if the spreadsheet is open, a lock is held, or the workbook changed after preview.
- Preserve the existing monthly-sheet layout, formulas, category validation, styles, and conditional formatting. If the implementation cannot preserve a feature, stop rather than silently dropping it.
- The workbook's existing category vocabulary is authoritative. Candidate category rules remain inactive until the owner approves them; ambiguous or unmatched rows require review.
- v1 supports adding and editing ledger rows; it does not delete transactions, create missing month sheets, or edit formula-managed cells.
- Use synthetic statements and generated workbook fixtures for automated tests. Do not use a real statement or workbook in tests or commits.

## Review Focus

- Encrypted, malformed, or partly unreadable PDFs must produce a clear issue and no partial write. Test in Task 2 with `test_password_and_malformed_statement_fail_closed`.
- Statements may omit a receipt number or contain repeated-looking legitimate transactions; dedupe must show match evidence and require a user decision, never silently discard or append. Test in Task 4 with `test_duplicate_candidates_are_reviewed_not_auto_skipped`.
- A workbook can change after preview or be open/locked by another process; the commit must reject stale or locked inputs without changing the original. Test in Task 4 with `test_stale_or_locked_workbook_is_unchanged`.
- Workbook formulas, validation, conditional formatting, styles, and tables may not be preserved by a library operation; unsupported features must block writes. Test fixture coverage in Task 1 with `test_fixture_contains_supported_features`, then preservation and fail-closed behavior in Task 4 with `test_formula_and_validation_survive_append` and `test_unsupported_feature_blocks_apply`.
- Cached formula values may be stale and transaction rows may have malformed dates, missing categories, or month/sheet mismatches; analysis must calculate from ledger inputs and display quality warnings. Test in Task 6 with `test_dashboard_totals_and_quality_warnings_use_ledger_values`.

---

## Repository Map

Create focused modules with these responsibilities:

- `finance_workflow/models.py` — typed transaction, issue, ledger, preview, and apply-result models shared by the CLI and R bridge.
- `finance_workflow/schema.py` — inspect supported workbook structure without writing to it.
- `finance_workflow/statement.py` — parse one selected statement into normalized transactions and validation issues; no workbook access or writes.
- `finance_workflow/categories.py` — suggestions from explicitly supplied, owner-approved rules and the category list read from the workbook.
- `finance_workflow/workbook.py` — read workbook schema/snapshot, locate target month sheets, preserve and validate workbook features, create backups, and perform guarded atomic replacement.
- `finance_workflow/operations.py` — compose parsing/category/workbook functions into import and edit previews and apply operations.
- `mpesa_import.py` — thin CLI over the shared operations; no direct workbook mutation.
- `R/app.R`, `R/modules/` — local dashboard, import review, and transaction editor; all writes call Python operations through `reticulate`.
- `tests/` — Python tests and synthetic fixtures. `R/tests/testthat/` — R-side behavior/bridge tests.
- `README.md`, `.gitignore` — explain safe operation and keep local-only artifacts out of version control.

Implementation should follow the repository's existing layout when it differs, without changing the interfaces below. First record any path adjustment in the relevant task's commit/review notes.

## Task 1: Define and characterize the workbook contract

**Files:**
- Create: `finance_workflow/__init__.py`
- Create: `finance_workflow/models.py`
- Create: `finance_workflow/schema.py`
- Create: `tests/fixtures/workbooks.py`
- Create: `tests/test_workbook_schema.py`

**Interfaces:**
- Produces `LedgerTransaction`, `WorkbookSchema`, `WorkbookSnapshot`, and `ValidationIssue` models for later tasks.
- `inspect_schema(path: Path) -> WorkbookSchema` reads sheet names, required columns, category validation source, formula-managed cells, and supported formatting features; it performs no writes.
- `read_snapshot(path: Path) -> WorkbookSnapshot` is implemented in Task 4 using this contract.
- Supported visible ledger columns are `Month`, `Date`, `Description`, `Category`, `Income`, `Expenses`, and `Balance`. Category choices are read from the workbook; they are not duplicated as an application-owned list.

- [x] **Step 1: Write failing schema/fixture tests**

  Add `test_inspect_schema_lists_month_sheets_and_columns`, `test_inspect_schema_reads_category_validation_values`, `test_inspect_schema_marks_formula_managed_cells`, `test_rejects_unknown_ledger_schema`, and `test_fixture_contains_supported_features`. Generate an `.xlsx` fixture with two month sheets, representative formulas, a category dropdown, category formatting, a table (if present in the supported workbook), and blank/summary rows. Assert the schema inventory identifies those features; row traceability is tested with `read_snapshot` in Task 4.

- [x] **Step 2: Run the tests and confirm the expected failures**

  Run: `pytest tests/test_workbook_schema.py -q`

  Expected: FAIL because the models, fixture contract, and schema inspector are not implemented.

- [x] **Step 3: Implement the shared model types in `finance_workflow/models.py`**

  Define typed `LedgerTransaction`, `ValidationIssue`, and `WorkbookSnapshot` records. Include transaction values, source sheet/row, category choices, formula-managed cell coordinates, and a SHA-256 workbook fingerprint. Keep PDF-only fields (such as receipt number and transaction status) in a separate parsed-statement model added in Task 2.

- [x] **Step 4: Implement the synthetic workbook fixture and `inspect_schema`**

  In `tests/fixtures/workbooks.py`, build fixtures entirely from synthetic values. Implement `inspect_schema(path: Path) -> WorkbookSchema` in `finance_workflow/schema.py`; reject absent/ambiguous required columns and report a structured issue instead of guessing. Do not open or include the owner's actual workbook.

- [x] **Step 5: Run the tests and verify the contract**

  Run: `pytest tests/test_workbook_schema.py -q`

  Expected: PASS; fixture assertions show source-row traceability, workbook-provided categories, formula-cell protection, and rejection of an unknown schema.

- [x] **Step 6: Commit the workbook contract**

  ```bash
  git add finance_workflow/__init__.py finance_workflow/models.py tests/fixtures/workbooks.py tests/test_workbook_schema.py
  git commit -m "feat: define finance workbook contract"
  ```

## Task 2: Parse and validate one explicitly selected M-Pesa PDF

**Files:**
- Create: `finance_workflow/statement.py`
- Create: `tests/fixtures/statements.py`
- Create: `tests/test_statement.py`
- Modify: `requirements.txt` only if the existing parser dependency is insufficient

**Interfaces:**
- Produces `ParsedTransaction`, `StatementParseResult`, and statement-level issues in `finance_workflow/models.py`.
- `parse_statement(path: Path, password_provider: Callable[[], str] | None = None) -> StatementParseResult`
- Accepts one explicit PDF path, never a directory or glob. It does not open or write a workbook.

- [x] **Step 1: Write failing parser tests**

  Add `test_parses_transaction_and_preserves_receipt_number`, `test_excludes_noncompleted_status_with_count`, `test_reports_missing_required_fields_without_silent_drop`, `test_rejects_directory_and_unsupported_file`, and `test_password_and_malformed_statement_fail_closed`. Use generated or hand-built synthetic PDF/text fixtures; do not add a real statement.

- [x] **Step 2: Run the parser tests and confirm they fail**

  Run: `pytest tests/test_statement.py -q`

  Expected: FAIL because `parse_statement` and its result models are not implemented.

- [x] **Step 3: Implement parsed transaction and result models**

  In `finance_workflow/models.py`, define `ParsedTransaction` with receipt number (optional if absent in source), timestamp, description, status, paid-in, withdrawn, and balance when supplied by the statement. Define `StatementParseResult` with accepted transactions, excluded-status counts, and structured issues. Never convert a malformed row into a successful transaction.

- [x] **Step 4: Implement `parse_statement` in `finance_workflow/statement.py`**

  Reuse the existing repository PDF parser where it supports the current statement format. Parse only the passed path, normalize dates/amounts, keep receipt identifiers, and mark only completed transactions as import candidates. If the PDF cannot be read or a required field cannot be validated, return issues that make the preview non-applicable. Obtain a password through the callback, not a command-line argument, log, or persisted setting.

- [x] **Step 5: Run the parser tests**

  Run: `pytest tests/test_statement.py -q`

  Expected: PASS; invalid or encrypted input produces issues and no applicable partial import.

- [x] **Step 6: Commit statement parsing**

  ```bash
  git add finance_workflow/models.py finance_workflow/statement.py tests/fixtures/statements.py tests/test_statement.py requirements.txt
  git commit -m "feat: parse selected M-Pesa statements"
  ```

## Task 3: Add owner-approved category suggestions

**Files:**
- Create: `finance_workflow/categories.py`
- Create: `tests/test_categories.py`
- Create: `tests/fixtures/category_rules.py`

**Interfaces:**
- `CategoryRule(pattern: str, category: str, match_type: Literal["exact", "prefix"])`
- `CategorySuggestion(category: str | None, rule: CategoryRule | None, reason: str)`
- `suggest_category(description: str, rules: Sequence[CategoryRule], workbook_categories: Sequence[str]) -> CategorySuggestion`
- Rules are supplied from owner-approved configuration. No candidate pattern from historical data is auto-enabled.

- [x] **Step 1: Write failing categorization tests**

  Add `test_exact_approved_rule_suggests_existing_category`, `test_category_not_in_workbook_is_rejected`, `test_unmatched_description_needs_review`, and `test_conflicting_rules_need_review`. Assert suggestions include their matched rule/reason and that unresolved cases return no category.

- [x] **Step 2: Run the categorization tests and confirm failure**

  Run: `pytest tests/test_categories.py -q`

  Expected: FAIL because the suggestion interface is not implemented.

- [x] **Step 3: Implement narrow rule matching in `finance_workflow/categories.py`**

  Match only exact or explicitly configured prefix rules; reject a rule whose target is absent from the workbook's category list. If multiple rules conflict or no rule matches, return a review-required suggestion rather than selecting the first match.

- [x] **Step 4: Run the categorization tests**

  Run: `pytest tests/test_categories.py -q`

  Expected: PASS; no broad defaults or unapproved category mappings are present.

- [x] **Step 5: Commit category suggestions**

  ```bash
  git add finance_workflow/categories.py tests/test_categories.py tests/fixtures/category_rules.py
  git commit -m "feat: add reviewable category suggestions"
  ```

## Task 4: Implement preview, duplicate review, and guarded workbook commits

**Files:**
- Create: `finance_workflow/workbook.py`
- Create: `finance_workflow/operations.py`
- Create: `tests/test_workbook_operations.py`
- Runtime only (ignored): `local-data/import-log.jsonl`
- Modify: `requirements.txt` only for a lock library if the standard library is not sufficient

**Interfaces:**
- `read_snapshot(path: Path) -> WorkbookSnapshot`
- `preview_import(source_pdf: Path, workbook_path: Path) -> ChangePreview`
- `preview_edits(workbook_path: Path, edits: Sequence[LedgerEdit]) -> ChangePreview`
- `apply_preview(workbook_path: Path, preview: ChangePreview, *, confirmed: bool) -> ApplyResult`
- `ChangePreview` contains the source fingerprint, per-row before/after proposal, destination sheet/row, category rationale, duplicate candidates, and blocking/nonblocking issues. `LedgerEdit` identifies a source sheet/row and allowed changed fields.
- `apply_preview` is the only workbook-writing entry point in the application.

- [x] **Step 1: Write failing operation tests**

  Add `test_preview_does_not_mutate_workbook`, `test_duplicate_candidates_are_reviewed_not_auto_skipped`, `test_unapproved_or_blocked_preview_cannot_apply`, `test_stale_or_locked_workbook_is_unchanged`, `test_backup_exists_and_original_survives_failed_replace`, `test_missing_month_sheet_blocks_import`, `test_formula_and_validation_survive_append`, `test_unsupported_feature_blocks_apply`, and `test_import_log_contains_metadata_only`. Compare fixture bytes or workbook snapshots before and after rejected previews/applies.

- [x] **Step 2: Run the operation tests and confirm failure**

  Run: `pytest tests/test_workbook_operations.py -q`

  Expected: FAIL because previews, locking, backup, and guarded apply are not implemented.

- [x] **Step 3: Implement `read_snapshot` and workbook fingerprinting**

  Read the existing monthly sheets and seven ledger columns, keep source row coordinates, derive categories from the workbook validation source, and distinguish blank/summary rows from transactions. Use a SHA-256 content fingerprint so any post-preview file change invalidates the preview. Do not create a workbook or missing month sheet.

- [x] **Step 4: Implement import/edit preview generation**

  Compose the parser and category suggestion functions for imports; show all proposed rows and issues. Flag likely duplicates using receipt number when available and date/amount/description as supporting evidence. Duplicate candidates require a per-row user decision (import or skip); do not automatically drop them. Reject unresolved required fields, missing month sheets, invalid categories, and edits to formula-managed cells.

- [x] **Step 5: Implement the single guarded write path**

  In `apply_preview`, require `confirmed=True`, no blocking issues, current fingerprint equality, the cross-process writer lock, and an explicit user confirmation that the spreadsheet is closed. Write to a temporary copy, create a dated local backup before replacement, apply only approved ledger changes, reopen and validate supported workbook features, then atomically replace the original. After a successful import, append a local audit record to ignored `local-data/import-log.jsonl` with timestamp, statement period, source basename, row/duplicate counts, and result—never transaction descriptions, amounts, or full local paths. On any error, retain the original and report the recovery location. Never store financial data in logs.

- [x] **Step 6: Run operation tests and inspect only synthetic fixture output**

  Run: `pytest tests/test_workbook_operations.py -q`

  Expected: PASS; preview is read-only, rejected writes leave the original unchanged, and accepted appends retain the fixture's supported formulas, styles, validation, conditional formatting, and table bounds.

- [x] **Step 7: Commit guarded workbook operations**

  ```bash
  git add finance_workflow/workbook.py finance_workflow/operations.py tests/test_workbook_operations.py requirements.txt
  git commit -m "feat: add guarded workbook previews and commits"
  ```

## Task 5: Make `mpesa_import.py` a preview-first CLI

**Files:**
- Modify: `mpesa_import.py`
- Create: `tests/test_import_cli.py`
- Modify: `README.md`

**Interfaces:**
- CLI takes one explicit `--statement PATH` and one existing `--workbook PATH`.
- Default operation creates and displays a preview. `--apply` may only proceed in an interactive terminal after the user reviews the preview and confirms; non-interactive calls remain preview-only.
- CLI delegates parsing, preview, and writes to `finance_workflow.operations`; no direct spreadsheet-library writes.

- [x] **Step 1: Write failing CLI tests**

  Add `test_default_invocation_is_preview_only`, `test_apply_requires_interactive_confirmation`, `test_noninteractive_apply_refuses_write`, `test_missing_workbook_is_not_created`, and `test_cli_passes_only_explicit_statement_path`. Stub the shared operations so tests assert the CLI never scans directories or invokes apply without confirmation.

- [x] **Step 2: Run the CLI tests and confirm failure**

  Run: `pytest tests/test_import_cli.py -q`

  Expected: FAIL because the current command flow does not implement the preview-first interface.

- [x] **Step 3: Implement the thin CLI in `mpesa_import.py`**

  Add argument parsing and a readable preview renderer showing transaction date, description, amount direction, proposed category/rule, destination month sheet, duplicate evidence, and warnings. Prompt once for confirmation only after rendering the complete preview. Never include passwords in arguments or logs.

- [x] **Step 4: Document import behavior and recovery in `README.md`**

  Document explicit file selection, preview-only default, duplicate resolution, approval, spreadsheet-closed requirement, backup location, and recovery. Remove or correct instructions that imply a normal invocation writes immediately or creates the authoritative workbook.

- [x] **Step 5: Run the CLI tests**

  Run: `pytest tests/test_import_cli.py -q`

  Expected: PASS; a missing workbook remains missing and no non-interactive run can write.

- [x] **Step 6: Commit the preview-first CLI**

  ```bash
  git add mpesa_import.py tests/test_import_cli.py README.md
  git commit -m "feat: make M-Pesa imports preview first"
  ```

## Task 6: Build the local analysis dashboard

**Files:**
- Create: `R/app.R`
- Create: `R/modules/dashboard.R`
- Create: `R/modules/transactions.R`
- Create: `R/tests/testthat/test-dashboard.R`
- Modify: repository-standard R dependency lock only if the project already uses one; otherwise document setup in `README.md`

**Interfaces:**
- `read_finance_snapshot(workbook_path)` in the R bridge returns normalized ledger rows plus source sheet/row and quality issues. It calls Python `read_snapshot`; R never opens the workbook with an independent writer.
- `run_finance_app(workbook_path = NULL)` starts Shiny bound to `127.0.0.1` only.

- [x] **Step 1: Write failing dashboard/bridge tests against synthetic data**

  Add `test_dashboard_totals_and_quality_warnings_use_ledger_values`, `test_dashboard_rows_keep_sheet_and_row_traceability`, and `test_refresh_reloads_only_on_user_action_or_file_change`. Include stale cached formula values, invalid dates, absent categories, and sheet/month mismatch in synthetic fixtures; assert calculated totals come from transaction rows rather than cached formulas.

- [x] **Step 2: Run the R tests and confirm failure**

  Run: `Rscript -e 'testthat::test_dir("R/tests/testthat")'`

  Expected: FAIL because the app and bridge are not implemented.

- [x] **Step 3: Implement the R-to-Python read bridge**

  In a focused module under `R/modules/`, load the shared Python package with `reticulate`, call `read_snapshot`, normalize date/amount types for display, and expose structured quality issues. Do not copy the workbook to a cloud service or write analysis output into it.

- [x] **Step 4: Implement dashboard and traceable transaction table**

  Show monthly income, expenses, net cash flow, category trends, recurring payments, large transactions, and data-quality warnings. Provide month/category filters and source sheet/row traceability. Refresh by a user-controlled action or file-change check; bind only to localhost.

- [x] **Step 5: Run the R tests**

  Run: `Rscript -e 'testthat::test_dir("R/tests/testthat")'`

  Expected: PASS; summary values reconcile to synthetic ledger rows and warnings remain visible.

- [x] **Step 6: Commit the local dashboard**

  ```bash
  git add R/app.R R/modules R/tests/testthat/test-dashboard.R README.md
  git commit -m "feat: add local finance analysis dashboard"
  ```

## Task 7: Add staged import review and user-approved R editing

**Files:**
- Create: `R/modules/import_review.R`
- Create: `R/modules/editor.R`
- Create: `R/tests/testthat/test-reviewed-edits.R`
- Modify: `R/app.R`, `README.md`

**Interfaces:**
- `stage_ledger_edits(workbook_path, edits) -> ChangePreview` calls Python `preview_edits`.
- `stage_statement_import(statement_path, workbook_path) -> ChangePreview` calls Python `preview_import`.
- `apply_reviewed_change(workbook_path, preview, user_confirmed) -> ApplyResult` calls Python `apply_preview`; this is the only app write path.
- Editable fields in v1: `Date`, `Description`, `Category`, `Income`, and `Expenses`. `Month`, `Balance`, formula-managed cells, receipt identifiers, and workbook structure are not editable in the app. Deletion is out of scope for v1.

- [x] **Step 1: Write failing interaction tests**

  Add `test_cancelled_edit_leaves_workbook_unchanged`, `test_apply_requires_preview_and_explicit_confirmation`, `test_editor_rejects_formula_managed_fields`, `test_external_change_invalidates_staged_preview`, and `test_app_routes_all_writes_through_python_apply`. Stub the bridge and assert no direct R workbook writer is called.

- [x] **Step 2: Run the R edit tests and confirm failure**

  Run: `Rscript -e 'testthat::test_dir("R/tests/testthat")'

  Expected: FAIL because staging and approval modules are not implemented.

- [x] **Step 3: Implement the staged transaction editor**

  Provide row selection and edit/add forms restricted to the editable fields above. Category choices come from the workbook snapshot. Edits remain staged in app state and have no effect on disk until Apply.

- [x] **Step 4: Implement import review and change-diff screens**

  Show each old/new value, target month sheet, category suggestion rationale, duplicate decision, and blocking/nonblocking warning. Require explicit user choices for duplicate candidates and unresolved categories. Cancel discards staging.

- [x] **Step 5: Wire explicit apply and post-commit reload**

  Apply stays disabled until the complete preview is displayed and the user confirms. The Python operation rechecks fingerprint, lock, and spreadsheet-closed conditions. On success, reload the workbook snapshot and show the committed result; on failure, preserve staging and show the safe error/recovery outcome without exposing transaction data in logs.

- [x] **Step 6: Run the R edit tests**

  Run: `Rscript -e 'testthat::test_dir("R/tests/testthat")'`

  Expected: PASS; cancel and failed/stale apply leave the workbook unchanged, and all successful writes pass through Python.

- [x] **Step 7: Commit reviewed R editing**

  ```bash
  git add R/app.R R/modules/import_review.R R/modules/editor.R R/tests/testthat/test-reviewed-edits.R README.md
  git commit -m "feat: add reviewed finance workbook editing"
  ```

## Task 8: Integration, privacy checks, and release gate

**Files:**
- Create: `tests/test_end_to_end.py`
- Modify: `README.md`, `.gitignore`
- Modify: R tests where integration coverage belongs

**Interfaces:**
- The release gate exercises only generated statements and workbook fixtures.
- `pytest -q` runs Python tests; `Rscript -e 'testthat::test_dir("R/tests/testthat")'` runs R tests.

- [x] **Step 1: Write end-to-end tests for the critical user flows**

  Add `test_preview_import_then_confirmed_append`, `test_duplicate_and_unresolved_category_block_until_reviewed`, `test_edit_cancel_and_apply`, `test_concurrent_writer_or_stale_preview_fails_safely`, and `test_analysis_reconciles_after_commit`. Verify backup creation and source-row traceability using synthetic files.

- [x] **Step 2: Add ignore rules and documentation for local-only artifacts**

  Ignore local workbook/statement paths, backups, app logs, preview exports, and machine-specific configuration without hiding tracked source fixtures. Document that outputs remain local, the app binds to `127.0.0.1`, and no cloud upload or telemetry is part of the workflow.

- [x] **Step 3: Run the complete Python suite**

  Run: `pytest -q`

  Expected: PASS for all synthetic parser, schema, category, operation, CLI, and end-to-end tests.

- [x] **Step 4: Run the complete R suite**

  Run: `Rscript -e 'testthat::test_dir("R/tests/testthat")'`

  Expected: PASS for dashboard, bridge, editor, import-review, and integration behavior.

- [x] **Step 5: Verify workbook rendering on generated fixtures**

  Open the generated fixture in Excel or LibreOffice and verify formulas, category dropdowns, conditional formatting, and appended row presentation. Record the app/library versions and observed result in the release notes; do not use the owner's real workbook as a test artifact.

- [x] **Step 6: Review repository privacy diff**

  Run: `git status --short` and inspect `git diff -- .gitignore README.md` plus the full staged file list. Expected: only source, tests, documentation, and synthetic fixtures are included; no personal workbook, statement, backup, preview, or transaction-level output is tracked.

- [x] **Step 7: Commit integration and release documentation**

  ```bash
  git add tests/test_end_to_end.py README.md .gitignore R/tests/testthat
  git commit -m "test: verify local finance workflow end to end"
  ```

## Owner Decisions / Safe Defaults

These choices are fixed for v1 unless the owner changes them before implementation:

- A missing month sheet blocks an import; the app/importer does not create one.
- Unmatched or conflicting category suggestions require a manual selection before apply.
- Duplicate candidates require a per-row import/skip decision; no automatic deduplication.
- No transaction deletion, workbook restructuring, category rename/merge, or formula-cell edit in v1.
- The spreadsheet application must be closed for any commit. Dashboard reading can coexist with a spreadsheet session, but a detected lock/open workbook blocks writes.
- If a real workbook uses unsupported Excel features that the tested library cannot preserve, write support remains disabled pending a safer approach.

## Self-Review Checklist

- Spec coverage: source-of-truth and workbook preservation (Tasks 1, 4); category vocabulary and explicit review (Task 3); selected-PDF parsing, duplicate checks, confirmation, and import log/privacy behavior (Tasks 2, 4, 5, 8); local analysis and data-quality flags (Task 6); user-approved R write-back (Task 7); backups, concurrency, recovery, and privacy (Tasks 4, 7, 8).
- Step granularity: each task starts with a focused failing test, identifies the implementation interface, gives an exact verification command, and ends with an independently reviewable commit.
- Type consistency: shared transaction/snapshot/preview/apply types are defined before consumers; both CLI and R bridge use the same `preview_*` and `apply_preview` operations.
- Review Focus: all five high-risk input/failure classes above have named tests in their owning tasks.
- Scope: no live financial-data migration, real statement import, category activation, transaction deletion, or automatic write-back is included.
