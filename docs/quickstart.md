# Local Finance Workflow Quickstart

This is the first-use path for the local finance workflow. It covers setup,
creating or selecting the canonical workbook, previewing a statement, opening
the R dashboard, and the current limits on write-back. For quick command lookup,
see the [cheatsheet](cheatsheet.md); for the full project setup and OpenClaw
configuration, see the [README](../README.md).

## Read this before trying an import

The current import screens can parse and display a preview, but they do not yet
provide controls for assigning categories to unresolved rows or choosing
whether duplicate candidates should be imported or skipped. The importer uses
only approved category rules, and none are supplied by the current CLI or R
import panel. As a result, normal imports with transaction rows are blocked
from applying. Do not treat `--apply` or the R confirmation checkbox as a way
to clear those row-level decisions, and do not bypass the guard by editing the
workbook or calling internal functions directly. Preview-only use is available;
review the [cheatsheet](cheatsheet.md#current-import-limitation) for details.

The current front ends also do not collect passwords for encrypted PDFs. Such
files return a `password_required` issue. Do not put a statement password in a
command argument.

## 1. Prepare the project environment

Run commands from the repository root (the directory containing
`mpesa_import.py`, `finance_workflow/`, and `R/`). Install the Python
dependencies and the R bridge packages once. The complete platform-specific
setup is in the [README](../README.md#setup); the essential activation commands
are below.

### macOS — Bash

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
export RETICULATE_PYTHON="$(pwd)/.venv/bin/python"
Rscript -e 'install.packages(c("shiny", "reticulate", "testthat"), repos="https://cloud.r-project.org")'
```

### Windows — PowerShell

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
$env:RETICULATE_PYTHON = (Resolve-Path .\.venv\Scripts\python.exe).Path
Rscript -e 'install.packages(c("shiny", "reticulate", "testthat"), repos="https://cloud.r-project.org")'
```

Keep `RETICULATE_PYTHON` set in the shell that launches R. It must point to
this checkout's `.venv` Python so R uses the same installed finance package.

## 2. Classification and migration review gates

Legacy categories are clues, not owner ground truth. Define Purpose, Tags,
Merchants, and Flow in the workbook tables, then set `Review Status` explicitly
to `owner-approved` for validated assignments. Pending, unknown, inactive, or
conflicting values remain unresolved and are never training evidence.

Migration is preview-first. Review aggregate conflict counts, require a separate
candidate path, and confirm candidate creation explicitly. The original source
workbook is never modified or implicitly selected as the active workbook.

Model results are suggestions only. Auto-assignment stays disabled until grouped
evaluation metrics and explicit support/risk gates are approved. Sparse or unseen
rows abstain. K-means cluster IDs are provisional and never become taxonomy labels.

## 3. Create or identify the canonical workbook

The only runtime ledger is `data/workbooks/finance.xlsx`. Keep it local and
private; Git ignores workbook files. Do not use a statement or another
spreadsheet as the workbook.

If you do not already have the canonical workbook, create its parent folder
and generate the blank template:

**macOS — Bash**

```bash
mkdir -p data/workbooks
python scripts/create_finance_template.py
```

**Windows — PowerShell**

```powershell
New-Item -ItemType Directory -Force .\data\workbooks | Out-Null
python .\scripts\create_finance_template.py
```

The generator refuses to replace an existing workbook unless `--replace` is
passed and the interactive confirmation `REPLACE` is typed. Replacement
creates a local timestamped backup; it also replaces the ledger with a blank
template. Do not use `--replace` to try to repair or refresh an existing
ledger. If a workbook already exists, open that file in Excel-compatible
software and confirm it is the intended local ledger instead.

For a quick privacy check, from the repository root:

```bash
git check-ignore -v data/workbooks/finance.xlsx
```

The command should report that the workbook path is ignored. Never add a real
statement, workbook, backup, preview, or screenshot to Git.

## 4. Preview one explicitly selected PDF

Keep the statement in a private local folder. Pass one PDF path explicitly;
the importer does not scan a folder. The preview prints transaction details,
so keep the terminal private.

**macOS — Bash**

```bash
python mpesa_import.py \
  --statement "/path/to/your/private/statement.pdf" \
  --workbook data/workbooks/finance.xlsx
```
python mpesa_import.py \
  --statement "/Users/benlominyo/.openclaw/workspace/mpesa_import/data/statements/unlocked.pdf" \
  --workbook data/workbooks/finance.xlsx

**Windows — PowerShell**

```powershell
python .\mpesa_import.py `
  --statement "C:\mpesa_import\data\statements\unlocked_2026.pdf" `
  --workbook .\data\workbooks\finance.xlsx
```

This is preview-only: it does not write to the workbook. Review each proposed
date, description, amount, category, destination month, and any warning. A
missing month sheet, unreadable PDF, unresolved category, duplicate candidate,
or other error means stop; the guard is working as intended. Keep the original
workbook unchanged while reviewing.

**Important:** In the current implementation, unresolved categories and
duplicates cannot be resolved in the CLI or R import panel. Therefore, do not
run the `--apply` form for an import expecting an interactive row-review flow;
the CLI will refuse blocked previews, and the R checkbox only confirms the
whole preview. Wait until the app exposes explicit per-row decisions before
applying statement imports.

## 5. Open the local R dashboard

With `RETICULATE_PYTHON` set as above and the workbook closed in Excel, start
the app from the repository root:

```bash
Rscript R/app.R data/workbooks/finance.xlsx
```

The Shiny app binds to `127.0.0.1` (local machine only). Use **Refresh from
workbook**, then filter by month or category. The dashboard displays income,
expenses, net, data-quality notices, and ledger rows with their source sheet
and row numbers.

The app has a staged edit panel. It allows changes to Date, Description,
Category, Income, and Expenses—never Balance or deletion. For a supported
edit, enter a source row, enter only the fields to change, choose **Stage
transaction edit**, and inspect the Before/After preview and warnings. Close
Excel before applying. If the preview is clean, tick **I reviewed the preview
and confirm apply**, then choose **Apply approved change**. A successful
write refreshes the dashboard and leaves a local backup.

**Current editor limitation:** the R panel currently routes staged row edits
to the January sheet; it has no month-sheet selector. Use it only for a row
from January. Do not assume a row number identifies the same transaction on
another sheet. The workbook must still pass validation, and edits to
formula-managed Balance cells are rejected.

## 6. Optional: use `/money_pulse`

When the repository's MCP server and direct-dispatch skill are configured on
the current machine/session, invoke:

```text
/money_pulse
```

This reports aggregates for the latest three completed months. A single
completed month can be selected as `/money_pulse YYYY-MM`, for example
`/money_pulse 2026-11`. The report contains income/expense/net totals,
category expense totals, and issue counts—not transaction details. Follow the
OpenClaw setup section in the [README](../README.md#openclaw-money-pulse-command)
to configure each machine. If `/money_pulse` or its direct MCP tool is
unavailable, stop and fix that setup; do not substitute a model-routed
analysis or send the workbook to another service.

## 7. Finish safely

- Close the workbook in Excel before any CLI or R write attempt. Do not
  coauthor through Excel/OneDrive/SharePoint while the app or CLI may write.
- If the workbook changes after a preview, discard that preview and start
  again. The fingerprint check prevents applying a stale preview.
- Import backups are stored under
  `data/workbooks/backups/finance/`; template-replacement backups are under
  `data/workbooks/backups/`. Runtime import metadata is written to
  `data/local-data/import-log.jsonl`. These are local-only paths.
- Do not put private statements, workbook copies, output screenshots, or
  transaction details into issues, CI logs, or Git.

For command variants and troubleshooting, continue to the
[cheatsheet](cheatsheet.md).
