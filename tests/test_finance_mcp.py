"""Boundary tests for the local, aggregate-only OpenClaw finance tool."""

from __future__ import annotations

from datetime import date, timedelta
import asyncio
import json
from pathlib import Path
import os
import shutil
import sys

from openpyxl import Workbook
from openpyxl.worksheet.datavalidation import DataValidation
import pytest


PRIVATE_DESCRIPTION = "MCP_TEST_PRIVATE_DESCRIPTION_4d83"
PRIVATE_RECEIPT = "MCP_TEST_PRIVATE_RECEIPT_920154"
PRIVATE_BAD_AMOUNT = "MCP_TEST_PRIVATE_BAD_AMOUNT_a62c"


def _require_mcp() -> None:
    """Skip locally when mcp is absent; the MCP CI job sets FINANCE_REQUIRE_MCP=1 so absence fails."""
    if os.environ.get("FINANCE_REQUIRE_MCP") == "1":
        import mcp  # noqa: F401 - a missing package must fail the MCP job, not skip it
        return
    pytest.importorskip("mcp", reason="install requirements-openclaw.txt for MCP tests")


def _last_completed_month(today: date) -> tuple[str, date, str]:
    month_end = today.replace(day=1) - timedelta(days=1)
    return month_end.strftime("%Y-%m"), month_end, month_end.strftime("%B")


def _write_synthetic_workbook(repo_root: Path) -> tuple[str, str]:
    workbook_dir = repo_root / "data" / "workbooks"
    workbook_dir.mkdir(parents=True)
    workbook_path = workbook_dir / "finance.xlsx"

    period, transaction_date, sheet_name = _last_completed_month(date.today())
    workbook = Workbook()
    categories = workbook.active
    categories.title = "Categories"
    categories.sheet_state = "hidden"
    categories["A1"] = "Food"
    categories["A2"] = "Income"
    sheet = workbook.create_sheet(sheet_name)
    sheet.append(["Synthetic Ledger"])
    sheet.append([])
    sheet.append(["Month", "Date", "Description", "Category", "Income", "Expenses", "Balance"])
    sheet.append([sheet_name, transaction_date.isoformat(), f"{PRIVATE_DESCRIPTION} {PRIVATE_RECEIPT}", "Food", None, 321.45, None])
    sheet.append([sheet_name, transaction_date.isoformat(), "Synthetic malformed amount", "Food", PRIVATE_BAD_AMOUNT, None, None])
    validation = DataValidation(type="list", formula1="Categories!$A$1:$A$2", allow_blank=True)
    sheet.add_data_validation(validation)
    validation.add("D4:D100")
    workbook.save(workbook_path)
    workbook.close()
    return period, str(workbook_path)


def _synthetic_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[str, str]:
    _require_mcp()
    from openclaw import finance_mcp_server

    repo_root = tmp_path / "finance repo"
    period, workbook_path = _write_synthetic_workbook(repo_root)
    monkeypatch.setattr(finance_mcp_server, "REPO_ROOT", repo_root)
    return period, workbook_path


def test_mcp_rejects_arbitrary_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    period, workbook_path = _synthetic_repo(tmp_path, monkeypatch)
    from openclaw import finance_mcp_server

    alternate_path = tmp_path / "another-workbook.xlsx"

    with pytest.raises(TypeError):
        finance_mcp_server.money_pulse(period=period, workbook_path=str(alternate_path))

    with pytest.raises(ValueError, match="period"):
        finance_mcp_server.money_pulse(period=str(alternate_path))

    assert Path(workbook_path).exists()


def test_mcp_output_omits_transaction_details(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    period, workbook_path = _synthetic_repo(tmp_path, monkeypatch)
    from openclaw import finance_mcp_server

    result = finance_mcp_server.money_pulse(period=period)
    serialized = json.dumps(result)

    assert result["periods"][0]["period"] == period
    assert result["periods"][0]["expense_total"] == 321.45
    assert result["periods"][0]["expense_totals_by_category"] == {"Food": 321.45}
    assert result["issue_counts"] == {"malformed_amount": 1}
    assert PRIVATE_DESCRIPTION not in serialized
    assert PRIVATE_RECEIPT not in serialized
    assert PRIVATE_BAD_AMOUNT not in serialized
    assert workbook_path not in serialized
    assert "source_row" not in serialized
    assert "source_sheet" not in serialized
    assert "message" not in serialized


def test_skill_uses_direct_dispatch() -> None:
    skill_path = Path(__file__).parents[1] / "openclaw" / "skills" / "money-pulse" / "SKILL.md"
    skill_text = skill_path.read_text(encoding="utf-8")
    frontmatter = skill_text.split("---", 2)[1]
    fields = {
        line.partition(":")[0].strip(): line.partition(":")[2].strip()
        for line in frontmatter.splitlines()
        if ":" in line
    }

    assert fields["name"] == "money-pulse"
    assert fields["user-invocable"] == "true"
    assert fields["disable-model-invocation"] == "true"
    assert fields["command-dispatch"] == "tool"
    assert fields["command-tool"] == "finance__money_pulse"


def test_mcp_stdio_server_runs_against_synthetic_repository(tmp_path: Path) -> None:
    _require_mcp()
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    source_root = Path(__file__).parents[1]
    repo_root = tmp_path / "isolated mcp repo"
    shutil.copytree(source_root / "finance_workflow", repo_root / "finance_workflow")
    shutil.copytree(source_root / "openclaw", repo_root / "openclaw")
    period, workbook_path = _write_synthetic_workbook(repo_root)
    server_path = repo_root / "openclaw" / "finance_mcp_server.py"

    async def call_server() -> tuple[list[str], bool, dict[str, object]]:
        parameters = StdioServerParameters(
            command=sys.executable,
            args=[str(server_path)],
            cwd=str(repo_root),
        )
        async with stdio_client(parameters) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                tools = await session.list_tools()
                result = await session.call_tool("money_pulse", {"period": period})
                payload = result.structuredContent
                if payload is None:
                    payload = json.loads("\n".join(block.text for block in result.content if hasattr(block, "text")))
                read_only = bool(tools.tools[0].annotations and tools.tools[0].annotations.readOnlyHint)
                return [tool.name for tool in tools.tools], read_only, payload

    tool_names, read_only, payload = asyncio.run(call_server())
    serialized = json.dumps(payload)

    assert tool_names == ["money_pulse"]
    assert read_only is True
    assert payload["periods"][0]["expense_total"] == 321.45
    assert PRIVATE_DESCRIPTION not in serialized
    assert PRIVATE_RECEIPT not in serialized
    assert PRIVATE_BAD_AMOUNT not in serialized
    assert workbook_path not in serialized
