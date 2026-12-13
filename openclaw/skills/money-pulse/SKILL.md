---
name: money-pulse
description: Show a privacy-minimized summary of completed finance months from the local ledger.
user-invocable: true
disable-model-invocation: true
command-dispatch: tool
command-tool: finance__money_pulse
command-arg-mode: raw
---

# Money Pulse

This command directly calls the local `money_pulse` MCP tool and bypasses the
model. It returns completed-month income, expenses, net totals, workbook
category expense totals, and data-quality issue counts. With no argument it
returns the latest three completed months; pass one completed `YYYY-MM` month
to select a single period.

Only period selectors are accepted. The tool reads the configured repository's
canonical `data/workbooks/finance.xlsx` and returns aggregates only. Never ask
for, display, or infer transaction descriptions, receipt numbers, source rows,
or other transaction-level details. If the direct MCP tool is unavailable or
the requested period is invalid, fail closed and report that the command could
not run; do not use a model-routed fallback or another workbook path.
