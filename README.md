# M-Pesa Statement Importer

A local finance tool that previews completed transactions from one explicitly
selected M-Pesa PDF and applies reviewed changes to an existing Excel finance
workbook. It does not create workbooks or silently write financial data.

## Requirements

- macOS with Python 3.10 or newer
- Excel-compatible workbook software for reviewing the output

## Setup

From this directory, create and activate a virtual environment, then install
the dependencies:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

The VS Code workspace is configured to use `.venv/bin/python`. Reopen the
workspace after creating the environment if the interpreter is not detected.

## Use

The CLI requires one explicitly selected PDF and one existing local workbook:

```sh
python mpesa_import.py --statement path/to/statement.pdf --workbook path/to/finance.xlsx
```

The default is preview-only. It does not create or change the workbook. Review the proposed rows, month sheets, categories, duplicate candidates, and warnings.

To request a write, run interactively:

```sh
python mpesa_import.py --statement path/to/statement.pdf --workbook path/to/finance.xlsx --apply
```

A write requires a rendered preview, an interactive terminal, explicit confirmation, a closed spreadsheet application, a matching workbook fingerprint, and an available writer lock. Duplicate decisions and unresolved categories must be resolved before apply. `--apply` is refused in non-interactive or CI runs.

The workbook is never created by the CLI. Backups and runtime audit metadata are local and ignored by Git. Password-protected PDFs use an interactive password prompt only; passwords are not command arguments or persisted settings.

The ledger columns are Month, Date, Description, Category, Income, Expenses, and Balance. Category suggestions come only from explicitly supplied owner-approved rules and the workbook's own category vocabulary.

## Sample

`data/samples/mpesa_sample.csv` is retained as synthetic test data. It is not used by the PDF preview CLI as statement input. Use a generated synthetic PDF fixture only for parser tests and do not place real statements under tracked directories.

## Repository map

- `mpesa_import.py` — current command-line entry point; the planned workflow will delegate shared operations to the Python package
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
- `data/statements/` and `data/workbooks/` — local statement exports and finance workbooks; keep private
- `local-data/` — ignored runtime logs, backups, and previews
- `assets/screenshots/` — project screenshots
- `docs/` — specifications and implementation plans
- `archive/` — legacy importer implementations

The shared package and R test directories are scaffolded for the local finance
workflow. Feature modules are added as their implementation tasks are completed.

## Local R dashboard

Install the R packages once:

```sh
Rscript -e 'install.packages(c("shiny", "reticulate", "testthat"), repos="https://cloud.r-project.org")'
```

Start the dashboard on localhost and pass the existing workbook path:

```sh
Rscript R/app.R path/to/finance.xlsx
```

The app binds to `127.0.0.1` only. It uses Python `read_snapshot` for workbook
inspection and never opens or writes the workbook through a second R writer.
Refreshes are user-triggered and the transaction table retains source sheet and
row traceability.

The dashboard also provides staged transaction edits and selected-PDF import
review. Only Date, Description, Category, Income, and Expenses can be staged.
Cancel or changing the staged preview has no disk effect. Apply remains gated by
explicit confirmation and the Python `apply_preview` operation, which rechecks
fingerprints, locks, backups, and workbook preservation before replacement.

## Privacy and release gate

Statement PDFs, CSV/TSV exports, Excel workbooks, backups, screenshots,
virtual environments, machine-specific configuration, previews, and generated
packaging files are excluded from Git. Runtime audit records contain metadata
only, never transaction descriptions or amounts.

The Shiny app binds only to `127.0.0.1`; the workflow has no cloud upload,
telemetry, or remote workbook synchronization. Automated tests use generated
statements and synthetic workbook fixtures only. Review `git status` and the
staged file list before publishing, and only add sample or synthetic data.
