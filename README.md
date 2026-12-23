# M-Pesa Statement Importer

A local finance tool that previews completed transactions from one explicitly
selected M-Pesa PDF and applies eligible reviewed changes to an existing Excel
finance workbook. The optional template generator can create a blank workbook;
the import path never creates one or silently writes financial data.

## Guides

- [Local Finance Workflow Quickstart](docs/quickstart.md) — setup and guided use
- [Cheatsheet](docs/cheatsheet.md) — commands, safety checks, and troubleshooting

## Requirements

- macOS or Windows with Python 3.10 or newer
- R with Rscript
- Excel-compatible workbook software for reviewing the output

## Setup

Create the Python environment and install dependencies from the repository root.
On macOS, use Bash:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
export RETICULATE_PYTHON="$(pwd)/.venv/bin/python"
```

To run the tests, install the development file instead. It adds pytest and the
API test client:

```sh
python -m pip install -r requirements-dev.txt
```

On Windows, use PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
$env:RETICULATE_PYTHON = (Resolve-Path .\.venv\Scripts\python.exe).Path
```

Install the R bridge packages once on either platform:

```sh
Rscript -e 'install.packages(c("shiny", "reticulate", "testthat"), repos="https://cloud.r-project.org")'
```

Keep `RETICULATE_PYTHON` set to this repository's venv interpreter when using
the R app. The app resolves its Python package from the repository location,
so it can be launched by an absolute `R/app.R` path while the shell is outside
the repository. The workbook field accepts an absolute path or a path relative
to the repository root.

The repository's only canonical runtime ledger is
`data/workbooks/finance.xlsx`. Keep it and all other real financial files local;
Git ignores them. The Python package, R app/modules, and Python/R test suites
are implemented. Automated tests use synthetic fixtures only.

## Use

The CLI requires one explicitly selected PDF and one existing local workbook:

```sh
python mpesa_import.py --statement path/to/statement.pdf --workbook data/workbooks/finance.xlsx
```

The CLI is preview-only. It never creates or changes the workbook. Review the proposed rows, month sheets, categories, duplicate candidates, and warnings. For an encrypted PDF, an interactive run asks for the password at a prompt.

Apply approved imports in the browser app (see the [Quickstart](docs/quickstart.md), section 8), not the CLI. An apply requires a preview, explicit confirmation, a closed spreadsheet application, a matching workbook fingerprint, and an available writer lock. Choose and approve a Purpose for every imported row; Flow, Tags, and Merchant are optional. Resolve each duplicate candidate as Import or Skip, save the decisions, then confirm Apply. The app rechecks the workbook and taxonomy fingerprints and refuses incomplete or stale decisions.

The import CLI never creates a workbook. Backups and runtime audit metadata are local and ignored by Git. For an encrypted PDF, an interactive CLI run asks for the password at a prompt; a non-interactive run reports a `password_required` issue and does not prompt. The browser app does not collect passwords yet. Never pass a password as a command argument or store it in settings.

Create a blank canonical workbook only when needed:

```sh
python scripts/create_finance_template.py
```

The generator refuses to overwrite an existing workbook by default. To replace
one, use `--replace`; it makes a timestamped copy under
`data/workbooks/backups/` and requires typing `REPLACE` in an interactive
terminal before writing the new template.

The ledger columns are Month, Date, Description, Category, Income, Expenses, and Balance. Category suggestions come only from explicitly supplied owner-approved rules and the workbook's own category vocabulary.

For statement imports, a missing legacy Category rule leaves that audit column
blank; it does not block the separate hierarchical review. Apply still requires
an explicit owner-approved Purpose and valid selected taxonomy links. Migration
candidates add workbook table ranges for classification registries and preserve
legacy categories in the candidate's category vocabulary so later guarded
imports remain usable.

The ledger fact columns are Month, Date, Description, Category, Income, Expenses, Balance, and a stable Transaction ID. Hierarchical classification is maintained in the Taxonomy, Merchants, Merchant Aliases, and Transaction Labels tables. Purpose is one leaf link, Tags may have multiple rows, and Flow remains separate. A label enters the reviewed training set only when Review Status is exactly `owner-approved`; pending or invalid edits fail closed.

### Legacy workbook migration

Migration preview is read-only. It reports stable transaction IDs derived from
the source workbook fingerprint and each source sheet/row; the reference list
contains IDs and coordinates only, not descriptions or transaction amounts.
When a legacy source has no Transaction ID column, the separate candidate gets
those generated IDs. Existing non-empty IDs are reused only if they are valid
and unique. Duplicate or malformed IDs block candidate creation. The selected
source remains unchanged, and the candidate path must not already exist.
Existing IDs must be non-empty strings of up to 128 ASCII characters,
starting with a letter or digit and otherwise using only letters, digits,
periods, underscores, colons, or hyphens; other values (including numeric
cells) are treated as malformed rather than silently rewritten.

**Migration is not yet exposed as a supported user command.** The migration
preview/candidate functions and `run_migration_cli()` handler exist in the
codebase and are tested with synthetic workbooks, but the public
`mpesa_import.py` entry point currently dispatches only the statement-import
CLI. It does not accept the `--source` / `--candidate` arguments, and the R
dashboard has no migration screen. The command used by an earlier version of
this section was therefore not runnable through the documented script. Do not
use internal Python functions or attempt this workflow with a real workbook.
The source remains unchanged by the current supported application; a public
migration workflow needs a dedicated, verified entry point before use.

## Sample

`data/samples/mpesa_sample.csv` is retained as synthetic test data. It is not used by the PDF preview CLI as statement input. Use a generated synthetic PDF fixture only for parser tests and do not place real statements under tracked directories.

## Repository map

- `mpesa_import.py` — preview-only command-line entry point; apply happens in the browser app
- `web/` — the browser app: sidebar navigation, a Get started checklist, Import, Organize, Ledger and Analytics
- `web/public/fonts/` — bundled Source Serif 4 and Inter (Latin, variable woff2), each with its SIL Open Font License text; the app loads no web fonts
- `finance_workflow/models.py` — shared transaction, issue, preview, and result types
- `finance_workflow/schema.py` — workbook structure inspection
- `finance_workflow/statement.py` — parsing of one explicitly selected statement
- `finance_workflow/categories.py` — suggestions from owner-approved rules and workbook categories
- `finance_workflow/workbook.py` — snapshots, feature checks, backups, locking, and guarded workbook replacement
- `finance_workflow/operations.py` — shared preview and apply operations used by the CLI and the local API
- `R/app.R` and `R/modules/` — read-only local analytics dashboard, including Trends
- `tests/` and `tests/fixtures/` — Python tests and synthetic-only input/workbook fixtures
- `R/tests/testthat/` — R-side bridge, dashboard, trends, and read-only guard tests
- `data/samples/` — synthetic sample input
- `data/statements/` — local statement exports; keep private and untracked
- `data/workbooks/finance.xlsx` — the sole canonical runtime ledger; keep private and untracked
- `data/local-data/` — ignored runtime import metadata logs
- `data/workbooks/backups/` — ignored workbook backups
- `assets/screenshots/` — project screenshots
- `docs/` — specifications and implementation plans

The shared Python package, R modules, and Python/R test suites are implemented.

## Local review app (TypeScript)

A browser review app runs on top of a local Python API. It can refresh the
index from the workbook, browse the ledger (read-only), preview and review a
statement import, approve rows one at a time or in confirmed batches, choose
Import or Skip for each duplicate, apply, and show monthly analytics. Excel
stays canonical. The SQLite file `local-data/finance.sqlite3` is a read index
rebuilt from the workbook, never a second copy to edit.

Requirements: Python packages from `requirements.txt` (the API uses
`requirements-api.txt`) and Node.js 22 or newer.

Build the app once, and again after pulling changes:

```sh
cd web && npm ci && npm run build && cd ..
```

Start the API, which also serves the built app:

```sh
python -m finance_workflow.api --workbook data/workbooks/finance.xlsx
```

Open <http://127.0.0.1:8765/> and select **Refresh from workbook**. The API
binds only to `127.0.0.1:8765`. It refuses requests whose Host is not loopback,
and changes whose Origin is not the app itself. Stop it with Ctrl-C.

Development mode with live reload: start the API as above, then run
`cd web && npm run dev` and open <http://127.0.0.1:5173/>. The dev server
forwards `/api` to the API on 8765.

- Suggestions from approved rules or the local model are shown beside each row
  and are never approvals. Every imported row needs an owner-approved Purpose,
  and every duplicate needs Import or Skip.
- Apply asks for confirmation and is sent once. If the response is lost, the
  app does not retry: check the ledger before importing that statement again.
- If the workbook changes after a preview, Apply is refused, and your choices
  stay on screen. Create a new preview.
- If the index looks stale, select **Refresh from workbook**. If it still
  fails, stop the API, delete `local-data/finance.sqlite3`, and start again:
  the index rebuilds from the workbook.
- **Organize** labels ledger rows by identical description (check, then apply); see the [Quickstart](docs/quickstart.md#classify-transactions).
- **Ledger** edits a row's date, description or amounts (check, then apply).
  The R dashboard is read-only analytics; the preview-only CLI remains available.

## Local R dashboard

Start the dashboard from the repository root and pass the canonical workbook
path (or use an absolute path to `R/app.R` when launching from another
directory):

```sh
Rscript R/app.R data/workbooks/finance.xlsx
```

From outside the repository, invoke the app by its full path; the relative
workbook argument is still resolved from the repository root:

```sh
Rscript "/path/to/mpesa_import/R/app.R" data/workbooks/finance.xlsx
```

The app binds to `127.0.0.1` only. It uses Python `read_snapshot` for workbook
inspection and never opens or writes the workbook through a second R writer.
Refreshes are user-triggered and the transaction table retains source sheet and
row traceability.

Sequential use from Excel, the CLI, the browser app and R is supported on
macOS and Windows. Close the workbook in Excel before applying a change in the
browser app. Simultaneous
Excel/OneDrive/SharePoint coauthoring with app or CLI writes is not supported;
sequential edits on either computer are supported.

The dashboard is read-only analytics: it stages and applies nothing. Imports,
labels and row edits happen in the browser app.

The **Trends** section shows monthly income, expenses, net, savings rate, a
trailing 3-month expense average and the month-over-month change, plus
**Unusual expenses**: rows far above their month's typical expense (robust
z-score over 3.5, months with at least 5 expenses). It uses base R only.

The **Local spending analytics** panel is read-only and runs on the selected
local workbook snapshot. Choose a year-month, an active Purpose root whose active
descendants define the Food numerator, and four distinct active Flow IDs for
expense, income, transfer, and refund. The app does not infer those meanings from
the taxonomy names. Choose a provisional cluster count and either text/merchant
patterns or spending-pattern features, then select **Run local analytics**.
Food results show the purchase denominator, Food numerator, coverage, and
excluded income/transfers/refunds; unavailable or ambiguous mappings show a
suppressed/mapping-required state instead of a synthetic result. Clusters are
exploratory, not taxonomy labels or import decisions. Aggregate cluster counts
and diagnostics are shown first; transaction rows are fetched only after you
select a cluster and explicitly request its local drill-down. These reports do
not modify the workbook, and the app rejects a drill-down if the workbook has
changed since the report was created.

## OpenClaw money-pulse command

The optional `/money_pulse` skill directly dispatches to a local stdio MCP
server and bypasses the model. It reads only the repository's
`data/workbooks/finance.xlsx` and returns completed-month totals, category
expense aggregates, and issue counts; it does not return transaction details.
Install its optional dependency in a separate environment from the repository
root, because `mcp` requires Pydantic 2 and cannot share the API's Pydantic v1
environment:

```sh
python3 -m venv .venv-mcp
.venv-mcp/bin/python -m pip install -r requirements-openclaw.txt
```

Register the server separately on each machine, from the repository root. On
macOS, use that MCP venv's Python and absolute paths:

```sh
openclaw mcp add finance \
  --command "$(pwd)/.venv-mcp/bin/python" \
  --arg "$(pwd)/openclaw/finance_mcp_server.py" \
  --cwd "$(pwd)" \
  --include money_pulse \
  --connect-timeout 30
openclaw mcp doctor finance --probe
```

A cold start of the server takes 5–12 seconds, longer than OpenClaw's default
5-second connect limit, so keep `--connect-timeout 30`.

Set `CLAW_WORKSPACE` to the active OpenClaw workspace path for that machine,
then install the repo-owned skill source:

```sh
CLAW_WORKSPACE="<active OpenClaw workspace path>"
mkdir -p "$CLAW_WORKSPACE/skills/money-pulse"
cp openclaw/skills/money-pulse/SKILL.md "$CLAW_WORKSPACE/skills/money-pulse/SKILL.md"
```

On Windows PowerShell:

```powershell
$repo = (Resolve-Path .).Path
openclaw mcp add finance `
  --command "$repo\.venv-mcp\Scripts\python.exe" `
  --arg "$repo\openclaw\finance_mcp_server.py" `
  --cwd $repo `
  --include money_pulse `
  --connect-timeout 30
openclaw mcp doctor finance --probe
```

Set `$clawWorkspace` to the active OpenClaw workspace path, then copy the skill:

```powershell
$clawWorkspace = "<active OpenClaw workspace path>"
New-Item -ItemType Directory -Force "$clawWorkspace\skills\money-pulse" | Out-Null
Copy-Item .\openclaw\skills\money-pulse\SKILL.md "$clawWorkspace\skills\money-pulse\SKILL.md"
```

On either machine, start a fresh session or refresh the skill catalog. Verify
the skill shows as `/money_pulse` and retains direct tool dispatch. Keep each
machine's OpenClaw configuration and workspace state local and untracked. Do
not configure a model-routed fallback; if direct
dispatch or MCP connectivity cannot be verified, leave the skill unavailable.

### Claude Code

Register the same server for Claude Code at user scope, so it is never
written into this public repository:

```sh
claude mcp add finance -s user -- "$(pwd)/.venv-mcp/bin/python" "$(pwd)/openclaw/finance_mcp_server.py"
```

Then add a user skill at `~/.claude/skills/money-pulse/SKILL.md` that calls
only `mcp__finance__money_pulse` with `period` (`latest` or one `YYYY-MM`) and
shows only the aggregates it returns. Unlike OpenClaw's direct dispatch,
Claude routes the call through the model, so the skill must forbid reading
the workbook or any other file. Start a new Claude session to load it.

## Privacy and release gate

Statement PDFs, CSV/TSV exports, Excel workbooks, backups, screenshots,
virtual environments, machine-specific configuration, previews, and generated
packaging files are excluded from Git. Runtime audit records contain metadata
only, never transaction descriptions or amounts.

The `.github/workflows/tests.yml` workflow runs on macOS and Windows in two
isolated jobs. The `tests` job installs `requirements-dev.txt` (the API
environment, pinned to Pydantic v1, plus pytest and the API test client) and
runs the Python suite except the MCP tests, then the R suite. The `mcp-tests`
job installs `requirements-openclaw.txt` (Pydantic 2 with `mcp`) plus pytest in
its own environment and runs `tests/test_finance_mcp.py`, failing
if `mcp` is missing rather than skipping. Both jobs run only the synthetic
fixtures. A pre-test guard
rejects tracked files in the local statement, workbook, log, and preview
directories; the workflow has read-only repository permissions and uploads no
artifacts. It does not use the canonical `finance.xlsx` or real statements.

The Shiny app binds only to `127.0.0.1`; the workflow has no cloud upload,
telemetry, or remote workbook synchronization. Automated tests use generated
statements and synthetic workbook fixtures only. Review `git status` and the
staged file list before publishing, and only add sample or synthetic data.
