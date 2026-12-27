# Local Finance Workflow Quickstart

This guide takes you from a fresh checkout to safely reviewing the local
dashboard, an M-Pesa statement import, and the available spending reports. It
covers macOS and Windows. For command lookup and stop/recovery cases, see the
[cheatsheet](cheatsheet.md). The [README](../README.md) describes the project
and its current limits.

## Important limits before you begin

- The Python CLI is preview-only. It never writes the workbook and does not
  collect per-row Purpose or duplicate decisions. Apply imports in the browser
  app (section 8).
- The browser app is the only place to change the workbook from this project:
  imports, labels (Organize) and row edits (Ledger). The R dashboard is
  read-only analytics.
- For an encrypted PDF, run the CLI in an interactive terminal; it asks for the
  password at a prompt. The browser app does not collect passwords yet. Never
  put a password in a command or script.
- The legacy-workbook migration handler is implemented and tested internally,
  but the public `mpesa_import.py` command, the browser app and the R dashboard do not expose it.
  Migration is therefore not a supported user workflow yet. In particular,
  `--source` and `--candidate` arguments are not accepted by the current
  script entry point.
- The browser app (section 8) reviews and applies imports, labels ledger rows
  on **Organize**, and edits a row's date, description or amounts on **Ledger**.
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
Rscript -e "install.packages(c('shiny', 'reticulate', 'testthat'), repos='https://cloud.r-project.org')"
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

The dashboard is read-only: it never changes the workbook. From the
repository root, start the app and pass the workbook path:

```bash
Rscript R/app.R data/workbooks/finance.xlsx
```

The app listens on `127.0.0.1` (this computer). In the app, verify the
**Workbook path**, select **Refresh from workbook**, then check the ledger,
quality notices, month/category filters, and the displayed income, expenses,
and net totals. If the selected workbook changes, refresh before continuing.

## 4. Review existing classifications and local analytics

Only labels with exact `owner-approved` status and valid active taxonomy
links count as reviewed report evidence. To review or change labels, use
**Organize** in the browser app (section 8).

The **Trends** section follows the Month and Category filters. It shows each
month's income, expenses, net and savings rate (net ÷ income), a trailing
3-month expense average and the change from the previous month. **Unusual
expenses** lists expense rows far above their month's typical expense (a robust
z-score over 3.5); months with fewer than 5 expenses are skipped. Months with
no rows count as zero, so the 3-month average always covers three calendar
months. The browser app's **Analytics** page shows the same tables from the
same Python code, so the two always agree.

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

The CLI prints transaction details and never changes the workbook. It does
not provide the row-level classification and duplicate controls an import
needs, so apply imports in the browser app: see **Import** in section 8.

## 6. Edit a ledger row

In the browser app (section 8), open **Ledger** and select **Edit** on the row.
Change the **Date**, **Description**, **Income (KES)** or **Expense (KES)**,
then select **Check**. When it says the edit is ready, select **Apply**.

- A date must stay in the month of the row's sheet; a row cannot move to
  another month.
- Leave an amount empty when the row has none. A row needs an income or an
  expense.
- Category is not editable here (Purpose replaced it); Excel can still change
  it. Balance stays a formula. Rows cannot be added or deleted by hand.
- Close the workbook in Excel before Apply. If the workbook changed since you
  opened the form, Check and Apply say so. Select **Refresh from workbook**
  (this closes the form), then select **Edit** again.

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

## 8. The browser app: imports, labels and row edits

This needs Node.js 22 or newer. From the repository root, build the app once:

```bash
cd web && npm ci && npm run build && cd ..
```

Close the workbook in Excel, then start the local API:

```bash
python -m finance_workflow.api --workbook data/workbooks/finance.xlsx
```

Open <http://127.0.0.1:8765/>. While the workbook is empty, the app opens on
**Get started**: three steps, in order: **Import a statement**, **Give rows
categories** and **Read your month**. Import is available as soon as the app
reaches the local API. Below the steps, **Refresh from workbook** re-reads the
workbook; use it (here or in the sidebar) after editing the workbook in Excel. The sidebar groups the
pages under **Work** (Import, Organize, Ledger) and **Insight** (Analytics).
Organize shows how many groups still need labels, and Ledger shows the row
count. On a phone, open the pages with **Menu**.

1. **Ledger** shows the indexed rows. **Edit** on a row changes its date,
   description or amounts (see section 6).
2. **Import**: choose a PDF and select **Create preview**. Suggestions appear
   in blue beside each row. They are not approvals. For each row, choose a
   Purpose and tick **I approve this classification**, or select rows and use
   **Set these values on selected rows**. Choose Import or Skip for each
   possible duplicate. Select **Save decisions**, check the summary, then
   select **Apply** and confirm. A duplicate with evidence `receipt` has the
   same M-Pesa Receipt No and amount as a ledger row: it was almost certainly
   imported already, so it starts as Skip and is listed under
   **Show: Already in the ledger**. A transaction charge shares its payment's
   Receipt No but has its own amount, so it is not flagged.

   **Import in rounds.** You do not have to decide every row at once. Approve
   about 10 rows across 2–3 Purposes, and give repeat payees a Merchant. Then
   choose **Import approved rows only**; every row you have not approved is
   marked **Leave out for now**. Save and apply. Then choose **Continue with the
   left-out rows**: the same statement is previewed again, rows already in the
   ledger start as Skip and move to **Show: Already in the ledger**, and the
   rest show suggestions learned from what you just applied. Accept the good
   suggestion groups and repeat. Model suggestions appear once the ledger has
   at least 2 different Purposes and the model is at least 75% sure; a Merchant
   rule suggests at once. To finish one month at a time, choose it in **Month**
   beside **Show**. Each month shows how many rows are left, or **done**. The
   suggestion groups then cover only that month; **All months** covers the whole
   statement.
3. **Analytics** shows Trends and Unusual expenses for the whole ledger, and
   monthly totals for a chosen month. Choose a Food Purpose group and four
   different Flows to see the food share.

Stop the API with Ctrl-C. If the index is stale, select **Refresh from
workbook**. If that fails, stop the API and delete `local-data/finance.sqlite3`.
It rebuilds from the workbook on the next refresh. If an Apply response is
lost, do not import the statement again until the ledger shows whether it was
applied.

### Classify transactions

**While importing.** Type in a Purpose, Flow, Merchant or Tag field to search.
If the name does not exist, choose `Create "<your text>"` to add it. For Purpose, `>`
makes a sub-category (`Food > Groceries`); a `/` stays part of the name. New
entries are saved only when you select **Apply**, together with the import, and
only if a row in that import uses them.
Until then, remove one from the **New entries** list; each entry there has its
own **Remove** button. Adding or removing an entry after **Save decisions**
turns Apply off until you save again. You can add a sub-category under any
Purpose that isn't currently chosen for a transaction on the page; if a Purpose
already has labelled transactions in the workbook, Check or Save will tell you
to add the new one elsewhere.

**Rows already in the ledger.** Open **Organize**.

1. Groups are rows with the same description, ignoring case and punctuation.
   Search, or switch between **Needs labels** and **All groups**.
2. Select one or more groups. Fill the form, or press **Use suggestion**.
   A suggestion is not an approval until you apply it.
3. Select **Check** and read the result.
4. Close the workbook in Excel, then select **Apply**. It replaces the Purpose, Flow and Tags on every row of
   the selected groups. A Merchant applies to the description.

Rows without a Transaction ID cannot be labelled here yet. If the workbook
changed (an Excel save, or an import in another tab), Apply is refused and your
choices stay on screen: reload the groups and check again. If the workbook is
open in Excel, Check and Apply say so: close it, then check again.

**Delete a term you do not want**, such as a typing mistake. Open **Organize**,
then **Saved terms**.

1. Choose the kind: Purpose, Flow, Merchant or Tag. **Only unused** hides the
   terms that rows still use.
2. If an import review is open, apply it first. A delete makes it out of date.
3. Close the workbook in Excel, then select **Delete** and confirm. The
   workbook is backed up first.

Transactions are never deleted. Rows that used the term lose only that value,
and rows that lose their Purpose go back to **Needs labels**. When you label
those rows again, choose their Flow and Tags again too: Apply replaces all
three. A Merchant's matching rules go with it. Delete a Purpose's
sub-categories before the Purpose.

Excel can still edit the Taxonomy and Merchants tables. Rename, retire and move
are Excel-only for now. Labels are set on **Organize**; a row's date,
description and amounts are edited on **Ledger**.

For fast commands and the recovery checklist, see the
[cheatsheet](cheatsheet.md).
