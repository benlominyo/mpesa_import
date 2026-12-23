# Local Finance Workflow Cheatsheet

Companion to the [Quickstart](quickstart.md). Run project commands from the
repository root. The default local ledger is
`data/workbooks/finance.xlsx`; statements and workbook contents stay local.

## Common commands

| Task | macOS — Bash | Windows — PowerShell |
|---|---|---|
| Activate Python environment | `source .venv/bin/activate` | `.\.venv\Scripts\Activate.ps1` |
| Point R to this checkout's Python | `export RETICULATE_PYTHON="$(pwd)/.venv/bin/python"` | `$env:RETICULATE_PYTHON = (Resolve-Path .\.venv\Scripts\python.exe).Path` |
| Create workbook folder | `mkdir -p data/workbooks` | `New-Item -ItemType Directory -Force .\data\workbooks \| Out-Null` |
| Create a new blank workbook | `python scripts/create_finance_template.py` | `python .\scripts\create_finance_template.py` |
| Preview one private PDF | `python mpesa_import.py --statement "/private/path/statement.pdf" --workbook data/workbooks/finance.xlsx` | `python .\mpesa_import.py --statement "C:\Users\you\Documents\statement.pdf" --workbook .\data\workbooks\finance.xlsx` |
| Start the dashboard | `Rscript R/app.R data/workbooks/finance.xlsx` | `Rscript .\R\app.R .\data\workbooks\finance.xlsx` |
| Build the browser review app (Node 22+) | `cd web && npm ci && npm run build && cd ..` | `cd web; npm ci; npm run build; cd ..` |
| Start the review API and app | `python -m finance_workflow.api --workbook data/workbooks/finance.xlsx`, then open `http://127.0.0.1:8765/` | `python -m finance_workflow.api --workbook .\data\workbooks\finance.xlsx`, then open `http://127.0.0.1:8765/` |
| Review app dev mode | API as above, then `cd web && npm run dev`, open `http://127.0.0.1:5173/` | API as above, then `cd web; npm run dev`, open `http://127.0.0.1:5173/` |
| Run browser end-to-end tests with installed Chrome (no bundled Chromium; port 5173 free) | `cd web && PLAYWRIGHT_CHANNEL=chrome npm run test:e2e` | `cd web; $env:PLAYWRIGHT_CHANNEL = "chrome"; npm run test:e2e` |
| Check the default workbook is ignored | `git check-ignore -v data/workbooks/finance.xlsx` | `git check-ignore -v data/workbooks/finance.xlsx` |

Setup details and first-use workflow are in the
[Quickstart](quickstart.md#1-prepare-the-environment). Install Python packages
with `python -m pip install -r requirements.txt`; install R's `shiny`,
`reticulate`, and `testthat` packages once. Keep `RETICULATE_PYTHON` set in the
shell that launches the dashboard.

## Which interface should I use?

- **Python CLI:** preview one selected PDF and inspect its proposed rows. It
  prints transaction details, is preview-only, and never writes the workbook.
  It has no per-row Purpose approval or duplicate Import/Skip controls. Apply
  imports in the browser app.
- **R dashboard:** read-only. View the ledger, totals, Trends (monthly totals,
  3-month average, unusual expenses), food share and provisional clusters. It
  changes nothing. Keep the screen private.
- **Browser review app:** review and apply imports with explicit approvals,
  confirmed batches and duplicate Import/Skip; ledger with row edits; monthly
  analytics and the same Trends as the R dashboard; edit a row's date, description or amounts on Ledger. Suggestions
  are never approvals. This is the only editing surface.
- **`/money_pulse`:** optional aggregate-only report when the local OpenClaw
  direct MCP command is configured. It is not a transaction search tool; see
  the setup instructions in the [README](../README.md#openclaw-money-pulse-command).

## Statement import: required review

In the browser app's **Import** page:

1. Close Excel or any spreadsheet app using the workbook.
2. Choose one PDF and select **Create preview**.
3. Read all proposed rows, amounts, destinations, warnings, and duplicate
   evidence. Suggestions are shown in blue; they are not approvals.
4. For each row to import, choose a Purpose and tick the approval box, or set
   values on selected rows. Flow, Tags, and Merchant are optional.
5. Resolve each duplicate candidate with **Import** or **Skip**. A skipped row
   is not written.
6. Select **Save decisions**, check the summary, then select **Apply** and
   confirm.

The writer checks workbook/taxonomy fingerprints and locks, creates a local
backup, validates a temporary workbook, and atomically replaces the original.
If anything changes after saving decisions, create a fresh preview. Do not bypass a blocked or stale preview.

## Dashboard and analytics

- Refresh after selecting the intended workbook. Month/category filters and
  income, expenses, net, and data-quality notices use the loaded ledger.
- The dashboard is read-only. Only exact `owner-approved` labels with valid,
  active taxonomy links count for training or analytics; a model suggestion is
  not approval. Review and change labels on **Organize** in the browser app.
- **Trends** follows the filters: monthly totals, savings rate, a trailing
  3-month expense average, month-over-month change, and unusual expenses
  (robust z-score over 3.5 within a month of at least 5 expenses). R and the
  browser app compute it with the same Python code (`finance_workflow/trends.py`).
- Imports store the M-Pesa **Receipt No** (column I). Duplicate evidence
  `receipt` means the same receipt and amount are already in the ledger.
- For analytics, choose a loaded year-month, a Food Purpose subtree, and four
  distinct active Flow IDs mapped to expense, income, transfer, and refund.
  The software does not infer Flow meaning from an ID or display name.
- Cluster reports are provisional exploration. They do not change taxonomy
  or approve transactions. Use the explicit member drill-down only when it is
  appropriate to display transaction rows on your local screen.

## Supported edits and migration limits

- **Ledger → Edit** in the browser app changes one row's Date, Description,
  Income or Expenses, on any month sheet. The date must stay in that sheet's
  month. Category is not editable here, Balance stays a formula, and rows
  cannot be added or deleted.
- Legacy workbook migration is **not currently exposed as a supported user
  command or dashboard flow**. Although an internal migration handler has
  synthetic tests, `python mpesa_import.py --source ...` is not accepted by
  the script entry point. Do not pass `--source` arguments to the import CLI
  or attempt to migrate a real workbook through internal APIs.
- Encrypted PDFs: an interactive CLI run asks for the password at a prompt.
  The dashboard does not collect passwords yet. Never put a password in a
  command argument, script, or shell history.

## Review app: ledger labels

- `GET /api/v1/ledger/groups`: ledger rows grouped by identical description,
  with pending suggestions. Query `status` is `needs_review` or `all`.
- `POST /api/v1/ledger/changes`: `check` previews label changes and new
  Purpose, Flow, Merchant or Tag entries; `apply` writes them through the
  guarded workbook write. A changed workbook gives 409 `stale_change`; reload
  the groups and check again.
- In **Organize**, Apply replaces Purpose, Flow and Tags on every row of the
  selected groups. Rows without a Transaction ID cannot be labelled yet.
  Rename, retire and move of taxonomy entries are Excel-only.

## Stop and recover

| Symptom | Safe action |
|---|---|
| Workbook is missing | Create a blank template only if no intended ledger exists. Never replace a real ledger to clear an error. |
| Statement path is invalid | Select one readable `.pdf` file, not a folder or spreadsheet export. |
| `password_required` | Run the CLI in a terminal and enter the password at the prompt. Never put it in a command or script. |
| `missing_month_sheet` | Stop; the importer does not create missing month sheets. |
| Missing Purpose approval | Choose an active Purpose leaf, explicitly approve it, and stage decisions again. |
| Unresolved duplicate | Select Import or Skip for each duplicate and stage decisions again. |
| Workbook or taxonomy changed | Refresh and create a new preview; old decisions are stale. |
| Workbook locked | Close Excel and other applications using the workbook; restart from a new preview. |
| Unsupported schema/feature | Keep the original unchanged and get the workbook contract reviewed; do not convert or force the write. |
| Review app shows a stale index | Select **Refresh from workbook**. If it fails, stop the API (Ctrl-C), delete `local-data/finance.sqlite3`, and start again; it rebuilds from the workbook. |
| Review app Apply response lost | Do not retry or re-import. Check the ledger to see whether the rows were applied. |
| `/money_pulse` unavailable | Check local MCP/direct-command configuration as described in the [README](../README.md#openclaw-money-pulse-command); do not send the workbook elsewhere. |

Import backups are stored under `data/workbooks/backups/finance/`;
template-replacement backups are under `data/workbooks/backups/`. The
metadata-only import log is `data/local-data/import-log.jsonl`. These paths are
local-only. Never commit real workbooks, PDFs, backups, previews, screenshots,
or transaction-level exports.
