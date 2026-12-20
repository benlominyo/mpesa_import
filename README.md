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

The default is preview-only. It does not create or change the workbook. Review the proposed rows, month sheets, categories, duplicate candidates, and warnings.

To request a write, run interactively:

```sh
python mpesa_import.py --statement path/to/statement.pdf --workbook data/workbooks/finance.xlsx --apply
```

A write requires a rendered preview, an interactive terminal, explicit confirmation, a closed spreadsheet application, a matching workbook fingerprint, and an available writer lock. The CLI has no row-level taxonomy or duplicate-decision controls; use the local R dashboard to review those decisions. In its selected-statement import panel, choose an active Purpose leaf and explicitly approve it for every row; Flow, Tags, and Merchant are optional. Resolve each duplicate candidate as Import or Skip, stage the decisions, inspect the resulting preview, then confirm Apply. The app rechecks the workbook, taxonomy, and statement fingerprints and refuses incomplete or stale decisions. CLI `--apply` is refused in non-interactive or CI runs.

The import CLI never creates a workbook. Backups and runtime audit metadata are local and ignored by Git. The current CLI and R import panel do not collect passwords for encrypted PDFs; they return a blocking password issue. Do not pass passwords as command arguments or store them in settings.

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

Create a candidate using local, owner-authored JSON files:

```sh
python mpesa_import.py \
  --source path/to/legacy.xlsx \
  --candidate path/to/candidate.xlsx \
  --create --confirm yes \
  --taxonomy-json path/to/taxonomy.json \
  --decisions-json path/to/decisions.json
```

The taxonomy JSON object has exactly three arrays. Node, merchant, and alias
records use the `TaxonomyNode`, `Merchant`, and `MerchantAlias` field names:

```json
{
  "nodes": [
    {"label_id": "purpose_root", "dimension": "purpose", "display_name": "Food", "parent_id": null, "active": true},
    {"label_id": "purpose_groceries", "dimension": "purpose", "display_name": "Groceries", "parent_id": "purpose_root", "active": true},
    {"label_id": "flow_expense", "dimension": "flow", "display_name": "Expense", "parent_id": null, "active": true}
  ],
  "merchants": [],
  "aliases": []
}
```

The decisions JSON object has a `decisions` array. Each record requires a
preview `transaction_id`, a string-array `tag_ids`, and boolean
`owner_approved`; Flow, Purpose leaf, Merchant, and Merchant Alias IDs are
optional. A per-transaction Merchant selection must include its matching
Merchant Alias because the workbook represents merchant links through aliases;
a Merchant ID alone cannot be persisted. Use only IDs printed by the preview
and taxonomy records supplied for this migration:

```json
{
  "decisions": [
    {
      "transaction_id": "00000000-0000-5000-8000-000000000000",
      "flow_id": "flow_expense",
      "purpose_leaf_id": "purpose_groceries",
      "tag_ids": [],
      "owner_approved": true
    }
  ]
}
```

The IDs above are placeholders, not usable transaction IDs. Keep both JSON
files local; they should contain taxonomy IDs and preview transaction IDs only,
never transaction descriptions, amounts, or exported ledger rows. Unknown,
inactive, malformed, or dimensionally invalid references block creation. Set
`owner_approved` to `false` for a pending proposal; it remains pending in the
candidate and is not training data. Omitting `--decisions-json` is allowed only
with explicit candidate confirmation: no owner decisions or labels are
collected, and the candidate is explicitly reported as pending/unclassified.
The candidate is never selected as the active workbook automatically.

For Excel refreshes, close Excel before a programmatic summary update, inspect the `Monthly Analysis` table, and confirm the preview before apply. The summary uses only validated owner-approved labels and records a Generated At / Taxonomy Version marker. Direct workbook edits require a fresh preview and should not be treated as refreshed until the marker is updated.

## Sample

`data/samples/mpesa_sample.csv` is retained as synthetic test data. It is not used by the PDF preview CLI as statement input. Use a generated synthetic PDF fixture only for parser tests and do not place real statements under tracked directories.

## Repository map

- `mpesa_import.py` — command-line entry point using the shared Python operations
- `finance_workflow/models.py` — shared transaction, issue, preview, and result types
- `finance_workflow/schema.py` — workbook structure inspection
- `finance_workflow/statement.py` — parsing of one explicitly selected statement
- `finance_workflow/categories.py` — suggestions from owner-approved rules and workbook categories
- `finance_workflow/workbook.py` — snapshots, feature checks, backups, locking, and guarded workbook replacement
- `finance_workflow/operations.py` — shared preview and apply operations used by the CLI and R bridge
- `R/app.R` and `R/modules/` — local analysis dashboard, import review, and staged transaction editor
- `tests/` and `tests/fixtures/` — Python tests and synthetic-only input/workbook fixtures
- `R/tests/testthat/` — R-side bridge, dashboard, and reviewed-edit tests
- `data/samples/` — synthetic sample input
- `data/statements/` — local statement exports; keep private and untracked
- `data/workbooks/finance.xlsx` — the sole canonical runtime ledger; keep private and untracked
- `data/local-data/` — ignored runtime import metadata logs
- `data/workbooks/backups/` — ignored workbook backups
- `assets/screenshots/` — project screenshots
- `docs/` — specifications and implementation plans
- `archive/` — legacy importer implementations

The shared Python package, R modules, and Python/R test suites are implemented.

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

Sequential use from Excel, the CLI, and R is supported on macOS and Windows.
Close the workbook in Excel before applying a CLI or R change. Simultaneous
Excel/OneDrive/SharePoint coauthoring with app or CLI writes is not supported;
sequential edits on either computer are supported.

The dashboard also provides staged transaction edits and selected-PDF import
review. Transaction edits can change only Date, Description, Category, Income,
and Expenses. Import review is separate: Purpose is required and owner-approved
for each imported row, Flow/Tags/Merchant are optional, and every duplicate
candidate needs an Import or Skip decision. Stage and inspect the resolved
preview before explicitly confirming Apply. Cancel or changing the staged
preview has no disk effect; the Python apply operation rechecks fingerprints,
locks, backups, and workbook preservation before replacement.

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
Install its optional dependency from the repository root:

```sh
python -m pip install -r requirements-openclaw.txt
```

Register the server separately on each machine, from the repository root. On
macOS, use the repository venv's Python and absolute paths:

```sh
openclaw mcp add finance \
  --command "$(pwd)/.venv/bin/python" \
  --arg "$(pwd)/openclaw/finance_mcp_server.py" \
  --cwd "$(pwd)" \
  --include money_pulse
openclaw mcp doctor finance --probe
```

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
  --command "$repo\.venv\Scripts\python.exe" `
  --arg "$repo\openclaw\finance_mcp_server.py" `
  --cwd $repo `
  --include money_pulse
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

## Privacy and release gate

Statement PDFs, CSV/TSV exports, Excel workbooks, backups, screenshots,
virtual environments, machine-specific configuration, previews, and generated
packaging files are excluded from Git. Runtime audit records contain metadata
only, never transaction descriptions or amounts.

The `.github/workflows/tests.yml` workflow runs the Python and R test suites on
macOS and Windows. It installs the Python requirements used by both suites and
the OpenClaw MCP tests, then runs only the synthetic fixtures. A pre-test guard
rejects tracked files in the local statement, workbook, log, and preview
directories; the workflow has read-only repository permissions and uploads no
artifacts. It does not use the canonical `finance.xlsx` or real statements.

The Shiny app binds only to `127.0.0.1`; the workflow has no cloud upload,
telemetry, or remote workbook synchronization. Automated tests use generated
statements and synthetic workbook fixtures only. Review `git status` and the
staged file list before publishing, and only add sample or synthetic data.
