"""Local read-only MCP server for privacy-minimized finance reports."""

from __future__ import annotations

from dataclasses import asdict
from datetime import date
from pathlib import Path
import re
import sys

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from finance_workflow.report import build_money_pulse
from finance_workflow.workbook import read_snapshot


WORKBOOK_RELATIVE_PATH = Path("data") / "workbooks" / "finance.xlsx"
_PERIOD_PATTERN = re.compile(r"\A([0-9]{4})-(0[1-9]|1[0-2])\Z")

mcp = FastMCP("finance")


def _select_period(period: str, *, today: date) -> tuple[date, int]:
    if period == "latest":
        return today, 3

    match = _PERIOD_PATTERN.fullmatch(period)
    if match is None:
        raise ValueError("period must be 'latest' or a completed YYYY-MM value")

    year, month = int(match.group(1)), int(match.group(2))
    if (year, month) >= (today.year, today.month):
        raise ValueError("period must refer to a completed calendar month")

    if month == 12:
        period_end = date(year + 1, 1, 1)
    else:
        period_end = date(year, month + 1, 1)
    return period_end, 1


@mcp.tool(
    annotations=ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    )
)
def money_pulse(period: str = "latest") -> dict[str, object]:
    """Return completed-month finance aggregates without ledger row details.

    ``period`` must be ``latest`` or one completed month in YYYY-MM format.
    The only workbook read is the repository's canonical finance.xlsx.
    """
    as_of, completed_months = _select_period(period, today=date.today())
    repository_root = REPO_ROOT.resolve()
    workbook_path = repository_root / WORKBOOK_RELATIVE_PATH
    if workbook_path.is_symlink() or not workbook_path.resolve().is_relative_to(repository_root):
        raise ValueError("canonical workbook must be a regular file inside the repository")

    snapshot = read_snapshot(workbook_path)
    report = build_money_pulse(snapshot, as_of=as_of, completed_months=completed_months)
    return asdict(report)


if __name__ == "__main__":
    mcp.run(transport="stdio")
