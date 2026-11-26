# M-Pesa Statement Importer

A command-line tool that reads M-Pesa statements and appends completed
transactions to an Excel finance workbook. It supports PDF, XLSX, CSV, TSV,
and TXT input files.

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

```sh
python mpesa_import.py path/to/statement.csv path/to/finance.xlsx --dry-run
python mpesa_import.py path/to/statement.csv path/to/finance.xlsx
```

The target workbook must already exist when using `--dry-run`. A normal run
creates a new workbook with ledger headers if the target does not exist. Keep
an original workbook backup before importing.

For password-protected PDFs, provide the password with `--password` or `-p`.
When run in an interactive terminal, the importer can prompt for it instead.

The ledger columns are Month, Date, Description, Category, Income, Expenses,
and Balance. Completed transactions are categorized using `CATEGORY_RULES` in
`mpesa_import.py`; unmatched transactions are labeled `Uncategorized`.

## Sample

`data/samples/mpesa_sample.csv` contains non-production example rows. To preview it, first
create a blank workbook in Excel or LibreOffice, then run:

```sh
python mpesa_import.py data/samples/mpesa_sample.csv path/to/finance.xlsx --dry-run
```

## Project layout

- `data/samples/` — synthetic sample input
- `data/statements/` — local statement exports; keep private
- `data/workbooks/` — local finance workbooks; keep private
- `assets/screenshots/` — project screenshots
- `docs/` — supplementary documentation
- `archive/` — legacy importer implementations

## Privacy

Statement PDFs, CSV/TSV exports, Excel workbooks, screenshots, virtual
environments, and generated packaging files are excluded from Git. Review
`git status` before publishing and only add sample or synthetic data.
