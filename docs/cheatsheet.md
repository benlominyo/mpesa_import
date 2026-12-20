# Local Finance Workflow Cheatsheet

Companion to the [Quickstart](quickstart.md). Run commands from the repository
root unless noted. The canonical ledger is always the local
`data/workbooks/finance.xlsx`.

## Commands

| Task | macOS — Bash | Windows — PowerShell |
|---|---|---|
| Activate Python env | `source .venv/bin/activate` | `.\.venv\Scripts\Activate.ps1` |
| Set R's Python | `export RETICULATE_PYTHON="$(pwd)/.venv/bin/python"` | `$env:RETICULATE_PYTHON = (Resolve-Path .\.venv\Scripts\python.exe).Path` |
| Make workbook folder | `mkdir -p data/workbooks` | `New-Item -ItemType Directory -Force .\data\workbooks \| Out-Null` |
| Create blank ledger | `python scripts/create_finance_template.py` | `python .\scripts\create_finance_template.py` |
| Preview one PDF | `python mpesa_import.py --statement "/private/path/statement.pdf" --workbook data/workbooks/finance.xlsx` | `python .\mpesa_import.py --statement "C:\Users\you\Documents\statement.pdf" --workbook .\data\workbooks\finance.xlsx` |
| Launch R dashboard | `Rscript R/app.R data/workbooks/finance.xlsx` | `Rscript .\R\app.R .\data\workbooks\finance.xlsx` |
| Check workbook is ignored | `git check-ignore -v data/workbooks/finance.xlsx` | `git check-ignore -v data/workbooks/finance.xlsx` |

Install once in the repository venv with:

```sh
python -m pip install -r requirements.txt
```

The R app also requires `shiny` and `reticulate`; see the
[README setup](../README.md#setup) for complete install commands. Keep
`RETICULATE_PYTHON` set when launching R.

## What each surface does

| Surface | Use it for | Write behavior |
|---|---|---|
| PDF CLI | Inspect one selected statement and its proposed rows | Default is preview-only. `--apply` requests an interactive confirmation, but blocked row-level review issues still cannot be resolved there. |
| R dashboard | Inspect totals, filters, data-quality warnings, source rows; stage an eligible January-row edit | Reads through Python. Edits require a preview, workbook closed, confirmation, lock/fingerprint checks, backup, and validation. |
| `/money_pulse` | Completed-month aggregate summary, when direct MCP dispatch is configured | Read-only; no transaction descriptions or source rows in its report. |

## Classification and migration release gates

Legacy Category values are migration clues, not ground truth. Purpose, Tags,
Merchants, and Flow are owner-defined. Only exact `owner-approved` label rows
enter training; pending or invalid Excel edits fail closed.

Migration previews show aggregate row/conflict counts only. Candidate creation
requires a distinct path and separate confirmation; it never changes the active
workbook selection. Model suggestions remain suggestions until measured grouped
metrics and explicit support/risk policy approval permit a facet/class. K-means
cluster IDs are provisional and cannot be used as taxonomy or import decisions.

Food-share reports disclose purchase denominators, unknown-Purpose coverage,
income/transfers/refunds, and the approved-Food numerator separately.

## Current import limitation

`preview_import` requires an approved category rule for each imported
description and requires an explicit decision for each duplicate candidate.
The current CLI calls it without rules, and neither CLI nor Shiny exposes
controls to change a proposed category or mark a duplicate import/skip.
Consequently, a normal import preview with rows has blocking issues and cannot
be applied through the shipped user interfaces yet. Use the CLI for
preview/inspection only; do not bypass this limit with direct API calls or
manual edits to the underlying workbook. The missing per-row decision UI is a
workflow gap, not a warning to ignore.

Encrypted PDFs are also not supported by the current CLI/R front ends; they
return a `password_required` issue. Do not place passwords in shell history or
command arguments. The R editor currently targets the January sheet only; it
does not expose a month-sheet selector.

## Write safety checklist

Before any write-capable operation:

1. Confirm the path is the intended local canonical workbook. ☑️
2. Close the workbook in Excel-compatible software. ☑️
3. Generate a fresh preview after the last workbook change. ☑️
4. Resolve every blocking issue through a supported UI; if no such control
   exists, stop rather than bypassing the guard.
5. Read the full Before/After preview. Keep the terminal and app private.
6. Give explicit confirmation only for the reviewed changes.
7. Confirm success, then reopen/refresh the workbook and check the result.

The software rechecks the workbook fingerprint and writer lock, creates a
local backup, validates the temporary workbook, and atomically replaces the
original. A stale preview, open workbook, lock, unsupported feature, invalid
category, unresolved duplicate, or failed validation must stop the write.

## Local-only files

| Item | Default location |
|---|---|
| Canonical ledger | `data/workbooks/finance.xlsx` |
| Statement PDF | User-selected private local path; not a tracked sample |
| Import backup | `data/workbooks/backups/finance/` |
| Blank-template replacement backup | `data/workbooks/backups/` |
| Metadata-only import log | `data/local-data/import-log.jsonl` |

Verify Git ignores the canonical workbook with:

```sh
git check-ignore -v data/workbooks/finance.xlsx
```

Never force-add private workbooks, statements, backups, previews, screenshots,
or local OpenClaw configuration.

## Common stop/recovery cases

| Message or symptom | Safe next step |
|---|---|
| Workbook missing | If no canonical ledger exists, create `data/workbooks/` and run the template generator. Never replace an existing ledger just to clear this message. |
| Statement is not a file / unsupported file | Select one readable `.pdf` file; folders and spreadsheet exports are not accepted by this workflow. |
| `password_required` | Current front ends cannot collect the PDF password. Stop; do not pass it as a command argument. |
| `missing_month_sheet` | Stop. The importer does not create month sheets automatically. |
| `category_review_required` | Stop. The current UI has no per-row category decision control. |
| `duplicate_review_required` | Stop. The current UI has no per-row duplicate import/skip control. |
| `stale_fingerprint` | Discard the preview, close Excel, refresh/re-run preview, and review it again. |
| `workbook_locked` | Close Excel and other workbook processes, then start again from a fresh preview. |
| Unsupported feature or schema warning | Do not convert the workbook or force the write; retain the original and get the workbook contract reviewed. |
| `/money_pulse` unavailable | Check the local MCP registration, direct tool availability, and fresh skill catalog per the [README](../README.md#openclaw-money-pulse-command). Do not fall back to model analysis. |

## OpenClaw summary selector

```text
/money_pulse          # latest three completed calendar months
/money_pulse 2026-11  # one completed YYYY-MM period
```

It reads only the configured canonical workbook and returns aggregates and
quality counts. It is not a transaction search tool and does not support a
different workbook path.
