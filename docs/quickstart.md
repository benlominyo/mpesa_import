# Local Finance Workflow Quickstart

This guide takes you from a fresh checkout to safely reviewing the local
dashboard, an M-Pesa statement import, and the available spending reports. It
covers macOS and Windows. For command lookup and stop/recovery cases, see the
[cheatsheet](cheatsheet.md). The [README](../README.md) describes the project
and its current limits.

## Important limits before you begin

- The Python CLI can preview an import, but it does not collect per-row
  Purpose or duplicate decisions. Use the R dashboard for a reviewed import;
  do not use CLI `--apply` for statement imports.
- The R dashboard currently stages row edits against the **January** sheet
  only. Do not use the editor for another month.
- Encrypted PDFs are not supported by the current front ends. They cannot ask
  for a password; do not put a password in a command or script.
- The legacy-workbook migration handler is implemented and tested internally,
  but the public `mpesa_import.py` command and R dashboard do not expose it.
  Migration is therefore not a supported user workflow yet. In particular,
  `--source` and `--candidate` arguments are not accepted by the current
  script entry point.
- Keep statements, workbooks, previews, and the dashboard on your machine.
  The app and CLI print or display transaction details.

## 1. Prepare the environment

Run the following from the repository root—the folder containing
`mpesa_import.py`, `finance_workflow/`, and `R/`.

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

Set `RETICULATE_PYTHON` in the same shell that starts R. It must point to this
checkout's `.venv` interpreter. If you open a new terminal, activate the venv
and set it again.

## 2. Select or create the local workbook

The usual local workbook path is `data/workbooks/finance.xlsx`. If you already
have a ledger, use its intended local path; do not replace it with a blank
template.

Create a blank workbook only when you do not already have the intended ledger.
From the repository root:

```bash
mkdir -p data/workbooks
python scripts/create_finance_template.py
```

On Windows PowerShell:

```powershell
New-Item -ItemType Directory -Force .\data\workbooks | Out-Null
python .\scripts\create_finance_template.py
```

The generator refuses to overwrite an existing workbook by default. Its
`--replace` option backs up the old file and requires typing `REPLACE`, but it
still replaces the ledger with a blank one; do not use it to repair or refresh
your data.

Confirm that Git ignores the usual private workbook path:

```bash
git check-ignore -v data/workbooks/finance.xlsx
```

The command should print a matching ignore rule. Never add a real workbook,
statement, backup, screenshot, or transaction-level export to Git.

## 3. Open and refresh the local dashboard

Close the workbook in Excel or other spreadsheet software before starting a
write-capable session. From the repository root, start the app and pass the
workbook path:

```bash
Rscript R/app.R data/workbooks/finance.xlsx
```

The app listens on `127.0.0.1` (this computer). In the app, verify the
**Workbook path**, select **Refresh from workbook**, then check the ledger,
quality notices, month/category filters, and the displayed income, expenses,
and net totals. If the selected workbook changes, refresh before continuing.

## 4. Review existing classifications and local analytics

The Classification Review table joins transactions to their Purpose path,
Flow, Merchant, Tags, and review status. Only labels with exact
`owner-approved` status and valid active taxonomy links are accepted as
reviewed training or report evidence. A suggestion is not owner approval.

To run the local spending reports:

1. Choose a year-month that appears in the loaded workbook.
2. Choose the Purpose node whose active descendants define the Food group.
3. Map four **distinct** active Flow IDs to expense, income, transfer, and
   refund. The app does not guess their meaning from their names.
4. Choose at least two provisional clusters and a feature mode, then select
   **Run local analytics**.

Food-share output shows its expense-purchase denominators, classified Purpose
coverage, Food numerator, and excluded income/transfers/refunds. Clusters are
exploratory only: they do not create taxonomy labels or approve imports. The
optional cluster drill-down displays local transaction rows, so keep the app
private.

## 5. Preview and review an M-Pesa statement import

Keep one readable PDF in a private local folder. The CLI is useful for
preview-only inspection:

### macOS — Bash

```bash
python mpesa_import.py \
  --statement "/path/to/private/statement.pdf" \
  --workbook data/workbooks/finance.xlsx
```

### Windows — PowerShell

```powershell
python .\mpesa_import.py `
  --statement "C:\Users\you\Documents\private-statement.pdf" `
  --workbook .\data\workbooks\finance.xlsx
```

The CLI prints transaction details and makes no workbook changes without
`--apply`. It does not provide the row-level classification and duplicate
controls needed by current identified imports. A normal CLI apply therefore
cannot complete the required review. Use the R dashboard instead:

1. In **Selected M-Pesa PDF**, enter the path to the one statement file.
2. Select **Preview selected statement**. Read the proposed date, description,
   amount, destination month, category rationale, and any duplicate evidence.
3. For every row you intend to import, select an active **Purpose leaf** and
   tick **I approve this Purpose and selected labels**. Flow, Tags, and Merchant
   are optional. A missing legacy Category rule leaves the old Category cell
   blank; it does not choose a Purpose for you.
4. For each duplicate candidate, explicitly choose **Import** or **Skip**.
   A skipped row is not appended. Do not guess if the evidence is unclear.
5. Select **Stage reviewed import decisions**. Review the complete resulting
   preview and any blocking issues. Do not continue unless each imported row
   has an owner-approved Purpose and every duplicate has a decision.
6. With the workbook closed in spreadsheet software, tick **I reviewed the
   preview and confirm apply**, then select **Apply approved change**.
7. Confirm the success result, refresh the dashboard, and inspect the new
   rows/classification.

Changing the workbook, taxonomy, or selected PDF after staging clears the
staged decisions or blocks apply. Refresh and start with a new preview; never
try to reuse a stale preview. Apply uses fingerprint and lock checks, creates
a local backup, validates the temporary workbook, and replaces the workbook
atomically. A validation error means stop and keep the original file.

## 6. Stage a supported ledger edit

The editor supports changes to Date, Description, Category, Income, and
Expenses; it does not delete transactions or allow editing formula-managed
Balance values. The current screen targets a source row on the **January**
sheet only.

Enter a January source-row number and only the fields to change, then select
**Stage transaction edit**. Read the Before/After preview and warnings. Close
the workbook in spreadsheet software, confirm the reviewed preview, and
select **Apply approved change**. Refresh and verify the resulting row. If the
row is not on January, stop; the UI has no month-sheet selector.

## 7. Keep data local and recover safely

- Import backups are under `data/workbooks/backups/finance/` and template
  replacement backups are under `data/workbooks/backups/`.
- The metadata-only import log is `data/local-data/import-log.jsonl`.
- If the workbook changed after a preview, close spreadsheet software and
  create a fresh preview.
- If the workbook is locked, close all applications using it and retry from a
  fresh preview.
- Stop on an invalid schema, missing month sheet, unsupported workbook
  feature, unresolved duplicate, missing Purpose approval, or other blocking
  issue. Do not bypass the guard or edit the workbook behind an open preview.

For fast commands and the recovery checklist, see the
[cheatsheet](cheatsheet.md).
