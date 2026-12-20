# OpenClaw Finance Workflow Adoption Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the existing local finance workflow OpenClaw-ready, use `data/workbooks/finance.xlsx` as its sole ledger, and support safe single-user use from macOS and Windows.

**Architecture:** The existing Python package remains the only workbook reader/writer and gains a read-only aggregate report. A repo-owned `/money_pulse` skill dispatches directly to a local stdio MCP tool, bypassing the model; the tool returns only aggregates and reads only the configured `finance.xlsx`. The CLI and R Shiny app continue to use the shared Python workflow, with portable locking and platform-independent project/Python path resolution.

**Tech Stack:** Python 3, openpyxl, pytest, portalocker, MCP Python SDK, R Shiny, reticulate, testthat, OpenClaw skills and MCP registry.

**Spec:** [Completed local-finance workflow baseline](../../2026-11-26-local-finance-workflow.md), plus the owner's 2026-12-12 request. The baseline's separate `docs/local-finance-workflow-plan.md` link is currently missing; Task 1 corrects that reference rather than assuming undocumented requirements.

## Global Constraints

- `data/workbooks/finance.xlsx` is the only canonical ledger. Other local spreadsheets are not runtime inputs.
- Keep workbook files, statements, transaction rows, financial aggregates, backups, and machine-specific paths out of Git, tests, CI logs, OpenClaw model context, and application logs.
- The `/money_pulse` command must use direct tool dispatch to a local MCP server (`command-dispatch: tool`); it must never fall back to model-invoked analysis. If the direct dispatch cannot be verified, leave the command disabled.
- The MCP tool accepts only a period selector, reads only `data/workbooks/finance.xlsx`, and returns period/category aggregates plus issue counts; it never returns descriptions, receipt numbers, source rows, or arbitrary file contents.
- All automated workbook and MCP tests use synthetic fixtures. Never use the owner's real workbook or statement as a test input.
- Preserve the existing preview → explicit approval → backup → lock/fingerprint check → atomic write sequence for all ledger changes. `/money_pulse` is read-only.
- Support macOS and Windows for local reads and approved writes. Only one writer may use the workbook at a time; Excel must be closed before the app or CLI applies a change. Simultaneous Excel/OneDrive coauthoring with app or CLI writes is out of scope.
- The template generator must back up an existing `finance.xlsx` before replacing it, and must not include that backup in Git. The user-provided template categories, month sheets, columns, title/header rows, styles, tables, and validation range are the target; use ordinary ASCII `$` characters in validation formulas.
- Preserve the existing repository, its one local commit ahead of `origin/main`, and the three existing untracked files until each is reviewed. Stage only intentional source, documentation, and synthetic tests.
- A GitHub push contains code, documentation, and synthetic fixtures only. Reconfirm remote privacy and inspect the exact staged names before pushing.

## Review Focus

- A generated or existing workbook may have missing sheets, malformed category validation, tables with no body rows, formulas, or unsupported features. Pin these to `test_template_schema_and_validation` and `test_template_refuses_unsafe_replacement` in Task 2.
- Two processes or Excel may hold the workbook on either operating system. Pin lock contention and Office lock-file handling to `test_second_writer_is_rejected` and `test_excel_lock_file_blocks_apply` in Task 3.
- The app may launch from a working directory other than the repository root, or from paths containing spaces and Windows separators. Pin root and interpreter resolution to `test_python_bridge_resolves_repo_from_app_path` and `test_python_path_for_windows_and_posix` in Task 4.
- Ledger rows can have malformed dates/categories or span multiple years; summaries must label completed periods correctly and count issues without exposing row content. Pin these cases to `test_money_pulse_completed_months_and_year_boundary` and `test_money_pulse_contains_aggregates_not_transaction_text` in Task 5.
- A slash command could accidentally route finance output through the model, accept an arbitrary workbook path, or leak local file contents. Pin direct-dispatch metadata, argument validation, and the fixed workbook boundary to `test_skill_uses_direct_dispatch`, `test_mcp_rejects_arbitrary_paths`, and `test_mcp_output_omits_transaction_details` in Task 6; audit staged files in Task 7.

---

## Repository Map

- `finance_workflow/` — shared schema, snapshot, parsing, preview, apply, and new report/template/locking operations.
- `mpesa_import.py` — existing preview-first PDF import CLI; leave its legacy helper code untouched unless a focused test proves a change is required.
- `R/app.R` and `R/modules/` — local dashboard, staged edit, and import review; resolve Python and project paths independently of the shell working directory.
- `openclaw/finance_mcp_server.py` — local read-only MCP tool exposing the aggregate report.
- `openclaw/skills/money-pulse/SKILL.md` — repo-owned, directly invocable OpenClaw skill source; installation copies this into the configured OpenClaw workspace skill directory.
- `scripts/` — template creation and per-platform setup helpers; scripts never stage or publish local finance data.
- `tests/` and `R/tests/testthat/` — synthetic Python and R tests only.
- `README.md` and `docs/` — accurate workflow state, macOS/Windows setup, OpenClaw skill installation, and single-writer/privacy instructions.

## Task 1: Correct the repository record and source-of-truth documentation

**Files:**
- Modify: `README.md`
- Modify: `docs/2026-11-26-local-finance-workflow.md`

**Interfaces:**
- Produces accurate user-facing setup and repository status documentation; no runtime API changes.

- [x] **Step 1: Replace the stale scaffold description in `README.md`**

  Identify the existing Python package, R modules, and test suites as implemented. Document `data/workbooks/finance.xlsx` as the only runtime workbook and say clearly that local financial files remain untracked.

- [x] **Step 2: Repair the completed-plan reference**

  In `docs/2026-11-26-local-finance-workflow.md`, replace the link to the missing `docs/local-finance-workflow-plan.md` with an explicit note that the completed plan itself records the baseline decisions and that no separate spec file is present.

- [x] **Step 3: Document the supported concurrency boundary**

  State that sequential use from Excel, CLI, and R is supported, but the workbook must be closed before apply and simultaneous Excel/OneDrive coauthoring with app/CLI writes is not supported.

- [x] **Step 4: Verify documentation paths and local-data exclusions**

  Run: `rg -n 'scaffolded|docs/local-finance-workflow-plan\.md' README.md docs/2026-11-26-local-finance-workflow.md`
  Expected: no stale scaffold statement or dangling spec path remains.

  Run: `git check-ignore -v data/workbooks/finance.xlsx`
  Expected: the local workbook is ignored by the repository rules.

- [x] **Step 5: Commit the documentation correction**

  ```bash
  git add README.md docs/2026-11-26-local-finance-workflow.md
  git diff --cached --check
  git commit -m "docs: align finance workflow status and data policy"
  ```

## Task 2: Add the safe finance workbook template

**Files:**
- Create: `finance_workflow/template.py`
- Create: `scripts/create_finance_template.py`
- Create: `tests/test_finance_template.py`
- Modify: `README.md`

**Interfaces:**
- Produces `create_finance_template(path: Path, *, replace_existing: bool = False) -> Path`.
- Produces a CLI that writes the user-specified template and requires an interactive confirmation for replacement of an existing file.

- [x] **Step 1: Write failing template tests**

  Add `test_template_schema_and_validation`, `test_template_refuses_unsafe_replacement`, and `test_template_backup_precedes_replacement`. Assert the `Categories` sheet contains the eight requested categories; twelve month sheets contain the seven requested columns on row 3; each month has the requested header style and table; and `inspect_schema()` reads all eight category choices from `Categories!$A$1:$A$8`.

- [x] **Step 2: Run the focused tests to verify the expected failures**

  Run: `pytest tests/test_finance_template.py -q`
  Expected: FAIL because the template module and generator do not exist.

- [x] **Step 3: Implement the template builder**

  Implement `create_finance_template(path: Path, *, replace_existing: bool = False) -> Path` in `finance_workflow/template.py`. Use the supplied category/month/header values, `TableStyleMedium2`, `D9EAD3` header fill, and category validation over `D4:D1000`. Use ASCII `$` in the validation range and keep workbook generation isolated from the import/apply code.

- [x] **Step 4: Implement safe command-line replacement**

  In `scripts/create_finance_template.py`, refuse an existing output by default. With `--replace`, create a timestamped backup under the ignored `data/workbooks/backups/` directory before writing and require an interactive confirmation. Never accept a statement file or directory as output.

- [x] **Step 5: Run template and schema tests**

  Run: `pytest tests/test_finance_template.py tests/test_workbook_schema.py -q`
  Expected: PASS; the generated template is recognized by `inspect_schema`, and an existing target is unchanged unless `--replace` is explicitly confirmed.

- [x] **Step 6: Promote the requested template to the local source-of-truth workbook**

  Back up the current ignored `data/workbooks/finance.xlsx`, run the template generator with explicit replacement confirmation, and validate the result using the read-only schema inspector. Keep the backup and workbook out of Git. Do not print or copy any transaction values during this operation.

- [x] **Step 7: Commit only generator source and synthetic tests**

  ```bash
  git add finance_workflow/template.py scripts/create_finance_template.py tests/test_finance_template.py README.md
  git diff --cached --check
  git commit -m "feat: add guarded finance workbook template generation"
  ```

## Task 3: Make workbook locking portable

**Files:**
- Create: `finance_workflow/locking.py`
- Modify: `finance_workflow/workbook.py`
- Modify: `requirements.txt`
- Modify: `tests/test_workbook_operations.py`

**Interfaces:**
- Preserves `writer_lock(path: Path)` and `is_workbook_locked(path: Path) -> bool` as the operations-layer API.
- `finance_workflow/locking.py` owns the cross-platform lock implementation; `finance_workflow/workbook.py` delegates to it and retains Office `~$` lock-file detection.

- [x] **Step 1: Write failing lock tests**

  Add `test_second_writer_is_rejected` and `test_excel_lock_file_blocks_apply`, using only a temporary synthetic workbook.

- [x] **Step 2: Run the focused tests to confirm current behavior is insufficient**

  Run: `pytest tests/test_workbook_operations.py -q`
  Expected: the Windows lock cases fail because the implementation imports POSIX-only `fcntl`.

- [x] **Step 3: Add a portable lock adapter**

  Add `portalocker` to `requirements.txt`. Implement nonblocking cross-process locking in `finance_workflow/locking.py`, preserving the current lock-file naming convention and raising a clear `BlockingIOError` for a held lock. Keep the Excel `~$<workbook-name>` check.

- [x] **Step 4: Route workbook operations through the adapter**

  Remove direct `fcntl` imports from `finance_workflow/workbook.py` and delegate both lock acquisition and lock detection to `finance_workflow/locking.py`.

- [x] **Step 5: Run workbook operation tests**

  Run: `pytest tests/test_workbook_operations.py -q`
  Expected: PASS on macOS and Windows; a second writer and an Office lock file both block apply without changing the workbook.

- [x] **Step 6: Commit the portable locking change**

  ```bash
  git add finance_workflow/locking.py finance_workflow/workbook.py requirements.txt tests/test_workbook_operations.py
  git diff --cached --check
  git commit -m "fix: support cross-platform finance workbook locks"
  ```

## Task 4: Make the R app and local setup work from macOS and Windows

**Files:**
- Create: `R/modules/python_bridge.R`
- Modify: `R/app.R`
- Modify: `R/modules/dashboard.R`
- Modify: `R/modules/editor.R`
- Modify: `R/modules/import_review.R`
- Create: `R/tests/testthat/test-python-bridge.R`
- Modify: `README.md`

**Interfaces:**
- Produces `finance_repo_root(app_file)` and `finance_python_path(repo_root, os_type = .Platform$OS.type, override = Sys.getenv("RETICULATE_PYTHON"))` in `R/modules/python_bridge.R`.
- All Python bridge functions resolve `finance_workflow` from the repository root rather than the shell's current directory.

- [x] **Step 1: Write failing path-resolution tests**

  Add `test_python_bridge_resolves_repo_from_app_path` and `test_python_path_for_windows_and_posix`. Use temporary repository paths containing spaces; test Windows `.venv/Scripts/python.exe`, POSIX `.venv/bin/python`, and an explicit `RETICULATE_PYTHON` override.

- [x] **Step 2: Run the focused R tests to verify failure**

  Run: `Rscript -e 'testthat::test_file("R/tests/testthat/test-python-bridge.R")'`
  Expected: FAIL because the shared path helper does not exist.

- [x] **Step 3: Implement the shared Python bridge setup**

  Resolve the repository root from the app/module path, select the platform-specific virtual-environment executable unless overridden, and provide one bridge initializer that adds the repository root to Python's import path. Return an actionable error when the environment is incomplete.

- [x] **Step 4: Route dashboard, editor, and import review through the bridge**

  Remove each module's `sys.path.insert(0, '.')` call and use the shared initializer. Preserve `run_finance_app()`'s localhost-only host and all existing preview/apply gates.

- [x] **Step 5: Document macOS and Windows setup and the single-writer workflow**

  Add Bash and PowerShell setup examples, including Python and R dependencies, `RETICULATE_PYTHON`, workbook path selection, and the rule that Excel must be closed before app/CLI writes. State that OneDrive/SharePoint coauthoring is not compatible with concurrent app or CLI writes; sequential edits on either computer are supported.

- [x] **Step 6: Run focused R tests**

  Run: `Rscript -e 'testthat::test_dir("R/tests/testthat")'`
  Expected: PASS; the app resolves the project and Python environment when launched from a path with spaces and from outside the repository root.

- [x] **Step 7: Commit the cross-platform R setup**

  ```bash
  git add R/app.R R/modules R/tests/testthat/test-python-bridge.R README.md
  git diff --cached --check
  git commit -m "feat: support macOS and Windows finance app setup"
  ```

## Task 5: Build a read-only money-pulse report

**Files:**
- Create: `finance_workflow/report.py`
- Modify: `finance_workflow/models.py`
- Create: `tests/test_money_pulse.py`

**Interfaces:**
- Produces `build_money_pulse(snapshot: WorkbookSnapshot, *, as_of: date, completed_months: int = 3) -> MoneyPulseReport`.
- `MoneyPulseReport` contains completed `YYYY-MM` periods, income/expense/net totals, expense totals by workbook category, and issue counts. It contains no transaction descriptions, receipt numbers, source rows, or absolute workbook path.

- [x] **Step 1: Write failing aggregate-report tests**

  Add `test_money_pulse_completed_months_and_year_boundary`, `test_money_pulse_contains_aggregates_not_transaction_text`, and `test_money_pulse_reports_empty_and_quality_issue_counts`. Use synthetic snapshots with multiple years, a partial current month, malformed rows, and unique synthetic descriptions/receipt values.

- [x] **Step 2: Run focused tests to confirm failure**

  Run: `pytest tests/test_money_pulse.py -q`
  Expected: FAIL because the report model and aggregator do not exist.

- [x] **Step 3: Implement the aggregate model and report builder**

  Implement `MoneyPulseReport` and `build_money_pulse(...)`. Group by transaction date rather than sheet label, include the latest three completed calendar months before `as_of`, compute income/expenses/net and category expense totals, and count existing data-quality issue codes without copying their row-specific messages.

- [x] **Step 4: Run report tests**

  Run: `pytest tests/test_money_pulse.py -q`
  Expected: PASS; periods are ordered, partial/current months are excluded, and serialized output contains no synthetic transaction description or receipt value.

- [x] **Step 5: Commit the report API**

  ```bash
  git add finance_workflow/models.py finance_workflow/report.py tests/test_money_pulse.py
  git diff --cached --check
  git commit -m "feat: add privacy-minimized finance summaries"
  ```

## Task 6: Add the local MCP tool and directly invocable OpenClaw skill

**Files:**
- Create: `openclaw/finance_mcp_server.py`
- Create: `openclaw/skills/money-pulse/SKILL.md`
- Create: `requirements-openclaw.txt`
- Create: `tests/test_finance_mcp.py`
- Modify: `README.md`

**Interfaces:**
- Exposes one MCP tool, `money_pulse(period: str = "latest") -> dict[str, object]`, which reads only the repository's `data/workbooks/finance.xlsx` and calls `build_money_pulse`.
- The tool accepts only `latest` or a validated `YYYY-MM` period selector; callers cannot supply arbitrary paths or statement files.
- The skill is named `money-pulse`, is user-invocable, sets `disable-model-invocation: true`, and dispatches directly to the registered MCP tool using `command-dispatch: tool`.

- [x] **Step 1: Write failing MCP boundary tests**

  Add `test_mcp_rejects_arbitrary_paths`, `test_mcp_output_omits_transaction_details`, and `test_skill_uses_direct_dispatch`. Use a generated synthetic workbook and assert the skill's frontmatter has direct dispatch, user invocation, and model invocation disabled.

- [x] **Step 2: Run MCP tests to confirm failure**

  Run: `pytest tests/test_finance_mcp.py -q`
  Expected: FAIL because the local server and skill source do not exist.

- [x] **Step 3: Implement a read-only local stdio MCP server**

  Add the MCP SDK to `requirements-openclaw.txt`. Resolve the ledger relative to the checked-out repository, call only `build_money_pulse`, validate period arguments, and return aggregate fields only. Write no report values or transaction data to logs or stderr.

- [x] **Step 4: Add the OpenClaw slash skill**

  Add `openclaw/skills/money-pulse/SKILL.md` with the exact frontmatter described above. It should explain that the command returns the latest completed-month pulse, category movement, and data-quality counts; it must not request or reveal transaction-level details. Use the runtime-registered MCP tool name and fail closed if unavailable.

- [x] **Step 5: Document per-machine OpenClaw installation**

  Document copying the repo-owned skill into the active OpenClaw workspace and registering the local stdio MCP server on macOS and Windows. Keep the OpenClaw config, workspace path, MCP arguments, and any personal identifiers out of Git. Do not enable a model-routed fallback.

- [x] **Step 6: Verify the direct-command contract with synthetic data**

  Run: `pytest tests/test_finance_mcp.py -q`
  Expected: PASS; only period arguments are accepted and the response contains aggregate metrics with no row-level values. In OpenClaw, verify `/money_pulse` is registered as a direct tool dispatch and can run against a temporary synthetic workbook; do not smoke-test with the real ledger.

- [x] **Step 7: Commit the skill and MCP source**

  ```bash
  git add openclaw/finance_mcp_server.py openclaw/skills/money-pulse/SKILL.md requirements-openclaw.txt tests/test_finance_mcp.py README.md
  git diff --cached --check
  git commit -m "feat: add local OpenClaw money pulse command"
  ```

## Task 7: Add cross-platform CI and complete the privacy release gate

**Files:**
- Create: `.github/workflows/tests.yml`
- Modify: `README.md`
- Modify: `.gitignore` only if a gap is found
- Review: existing untracked `R/modules/.gitkeep`, `tests/__init__.py`, and `tests/fixtures/__init__.py`

**Interfaces:**
- Produces a CI workflow that runs synthetic Python tests on Windows and macOS and the R test suite on supported runners.
- Produces a reviewed release snapshot containing source, docs, and synthetic tests only.

- [x] **Step 1: Add a macOS/Windows test matrix**

  Run `pytest -q` on `macos-latest` and `windows-latest`; install R and run `Rscript -e 'testthat::test_dir("R/tests/testthat")'` on both where dependencies are available. CI must never download or use `finance.xlsx` or real statements.

- [x] **Step 2: Review and classify the existing untracked files**

  Confirm each untracked file is intentional source/test scaffolding before staging. Keep unrelated work untouched and never use `git add -f` on local finance data.

- [x] **Step 3: Run complete verification**

  Run: `pytest -q`
  Expected: PASS using synthetic fixtures only.

  Run: `Rscript -e 'testthat::test_dir("R/tests/testthat")'`
  Expected: PASS using synthetic fixtures only.

- [x] **Step 4: Audit the exact publication contents**

  Run: `git status --short`, `git diff --check`, `git diff --cached --check`, and `git diff --cached --name-status`.
  Expected: only approved source, documentation, configuration, and synthetic fixtures are staged; no workbook, statement, backup, preview, or personal config is present. Verify the workbook remains ignored with `git check-ignore -v data/workbooks/finance.xlsx`.

- [x] **Step 5: Commit the CI and release notes**

  ```bash
  git add .github/workflows/tests.yml README.md .gitignore
  git diff --cached --name-status
  git diff --cached --check
  git commit -m "ci: verify private finance workflow on macOS and Windows"
  ```

- [x] **Step 6: Verify the GitHub destination and push**

  Confirm the authenticated GitHub owner, repository privacy, and `origin` URL; inspect the target branch and the exact commits to be pushed. Push only the reviewed source/docs/tests commits. Verify remote branch and private visibility afterward; do not upload local workbook or backups.

## Deferred Python and R Improvement Ideas

These are backlog candidates only; do not implement them as part of this plan:

- Rolling category and cash-flow trends with clear comparison periods.
- Recurring-payment detection with confidence and evidence, not automatic categorization.
- Outlier and data-quality review queues for unusually large or inconsistent rows.
- Budget-versus-actual and what-if cash-flow scenarios that never modify the ledger.
- Import confidence summaries and duplicate evidence improvements.

## Owner Decisions and Safe Defaults

- `/money_pulse` is read-only and direct-dispatch only; the finance report never enters model context. If OpenClaw cannot prove that route, keep the skill unavailable rather than weakening the privacy boundary.
- The generated template is the requested source-of-truth layout. Before replacing the existing local `finance.xlsx`, back it up locally; neither the workbook nor backup is a commit artifact.
- The R app and CLI may be used sequentially on either computer. Simultaneous Excel collaboration, OneDrive synchronization, and app/CLI writes to the same workbook are not supported.
- The new skill source lives in the repository, but each machine's OpenClaw workspace and MCP configuration are local setup state and remain untracked.

## Self-Review Checklist

- **Spec coverage:** source-of-truth and docs (Tasks 1–2); requested workbook template and safety (Task 2); Windows locks and paths (Tasks 3–4); read-only decision summary (Task 5); slash skill and strict privacy boundary (Task 6); cross-platform proof and private publication audit (Task 7).
- **Step granularity:** every implementation step names one artifact or check, with a focused test/command and expected result; commits are scoped by deliverable.
- **Type consistency:** report builder consumes `WorkbookSnapshot` and returns `MoneyPulseReport`; MCP `money_pulse` consumes only a period selector and calls that report builder; the slash skill dispatches to the MCP tool without an LLM fallback.
- **Review Focus:** all five listed failure classes have named tests in the task that owns the behavior.
- **Proportion:** this plan covers only the requested OpenClaw, Windows, source-of-truth, and privacy work; later analytics ideas remain deferred.
