# Retire R editing, keep R analytics

Status: proposed, 2026-12-23. Builds on `2026-12-22-classification-entry-design.md` (D3 reserved `field_edits` on `POST /api/v1/ledger/changes` for this work). Branch base: `feat/classification-entry` (PR #21).

## Problem

The R/Shiny dashboard has two jobs today: it edits data (import review, row edits) and it analyses data (totals, food share, provisional clusters). Its dropdowns are unreliable, and the web app now handles import review and labelling. Keeping two editing surfaces means two sets of safeguards to keep in sync. One write path is still missing from the web app: editing a ledger row's date, description or amounts. That is the last thing keeping the R editing views alive.

## Decisions

### E1. Web app edits ledger facts through the existing change endpoint

`POST /api/v1/ledger/changes` gains `field_edits` alongside `label_changes`. The `check` and `apply` modes, the fingerprints, the 409 codes and the guarded write all stay the same.

A field edit is `{transaction_id, date_iso, description, income_minor, expense_minor}`. It carries the full new values for the row's editable facts. The server compares them with the current values and writes only what changed.

- **Editable fields:** Date, Description, Income and Expenses, the same fields the R editor offered.
  - Category is excluded. It is the legacy column, superseded by Purpose.
  - Balance stays formula-managed.
- **Targets:** a row is identified by its Transaction ID or, for legacy rows without one, by the index's `Sheet:row` key. Field edits work on legacy rows; label changes still need a real ID.
- **Validation codes.** All are fixed messages and all fail closed:

  | Code | When |
  |---|---|
  | `unknown_transaction` | The row cannot be found. |
  | `duplicate_change` | The same row appears twice in `field_edits`. |
  | `no_field_change` | Nothing differs from the current values. |
  | `date_outside_sheet_period` | The new date falls outside the row's sheet period. A row never moves sheets. |
  | `invalid_description` | Empty after trimming, over 1000 characters, a control character, or a leading `=` (openpyxl would store it as a formula). |
  | `invalid_amount` | Below 0, over 10^12 minor units, or both amounts empty. |
  | `edit_conflict` | One request edits a row's description and also sets its merchant. The alias would be derived from the old text. |

- **Money:** amounts cross the API as integer KES minor units. They are converted to a Decimal for the Excel cell, never through binary float arithmetic on the client.
- **Index refresh:** after apply, the SQLite index refreshes, the same as for label changes.

### E2. One row at a time in the UI

The Ledger page gets an **Edit** button on each row. It opens an inline form under that row:

- **Fields:** a date input, a description input, and two amount inputs in KES.
- **Flow:** the same **Check**, then **Apply** flow as Organize. Apply is enabled only for the exact values that passed Check.
- **Fingerprints:** taken from the workbook status the page already loads.
- **Errors:** they keep the form open with the owner's input intact.

Bulk fact editing is out of scope.

### E3. R becomes read-only analytics

Everything in R that stages or applies a change is removed:

- statement import and decisions
- row edit staging
- the apply checkbox and button
- the classification review table
- the modules `editor.R`, `import_review.R` and `classification.R`
- their tests

These parts stay:

- refresh from the workbook
- month and category filters
- income, expenses and net
- the read-only ledger table
- data-quality warnings
- food share and provisional clusters, with drill-down

A test asserts that no R source calls a Python write or preview entry point. The web Ledger note stops sending people to R for edits.

### E4. Base-R trend analytics

R adds a **Trends** section built on base R and `stats` only. Each addition must earn its place without new packages.

- **Monthly totals:** income, expenses, net and savings rate (net ÷ income, blank when income is 0) for each month.
- **Smoothing and change:** a trailing 3-month average of expenses (`stats::filter`, `sides = 1`), plus the month-over-month change in expenses.
- **Unusual expenses:** expense rows whose robust z-score (`0.6745 × (x − median) / MAD`) exceeds 3.5 within their month. Months with fewer than 5 expense rows, or with MAD = 0, are skipped.

Packages considered for later, and not added now:

- `slider` (rolling windows)
- `tsibble` and `fable` (time-series modelling)
- `anomalize` and `timetk` (STL decomposition plus IQR/GESD outliers)

STL-based methods need at least 2 full seasonal cycles (24 months) to be meaningful, which the ledger does not yet have.

## Not in scope

- Migrating `Funds Spreadsheet_UNI.xlsx`.
- The UI redesign.
- Bulk fact edits.
- Editing Category.
- Deleting or adding ledger rows by hand.
- Moving a row to another sheet.

## Privacy

There is no new logging. Issue messages come from a fixed table. The R Trends tables show only local data on the loopback dashboard. Fixtures are synthetic.
