from __future__ import annotations

import importlib.util
import io
from pathlib import Path
import subprocess
import sys
from types import ModuleType

import pytest
from openpyxl import Workbook, load_workbook

from finance_workflow.schema import inspect_schema


MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
CATEGORIES = (
    "Income",
    "Food",
    "Transport",
    "Utilities",
    "Phone",
    "Personal",
    "Data",
    "Uncategorized",
)
HEADERS = ("Month", "Date", "Description", "Category", "Income", "Expenses", "Balance")


def _create_template():
    from finance_workflow.template import create_finance_template

    return create_finance_template


def _load_cli() -> ModuleType:
    script_path = Path(__file__).parents[1] / "scripts" / "create_finance_template.py"
    spec = importlib.util.spec_from_file_location("create_finance_template_cli", script_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load template CLI from {script_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_template_schema_and_validation(tmp_path: Path) -> None:
    path = tmp_path / "synthetic_finance.xlsx"

    result = _create_template()(path)

    assert result == path
    workbook = load_workbook(path, data_only=False)
    assert workbook.sheetnames == ["Categories", *MONTHS]
    assert workbook["Categories"].sheet_state == "hidden"
    assert tuple(workbook["Categories"].cell(row, 1).value for row in range(1, 9)) == CATEGORIES

    for month in MONTHS:
        sheet = workbook[month]
        assert sheet["A1"].value == f"{month} Finance Ledger"
        assert all(sheet.cell(2, column).value is None for column in range(1, 8))
        assert tuple(sheet.cell(3, column).value for column in range(1, 8)) == HEADERS
        assert all(sheet.cell(3, column).fill.fgColor.rgb == "00D9EAD3" for column in range(1, 8))
        assert all(sheet.cell(3, column).font.bold for column in range(1, 8))

        table = sheet.tables[f"Ledger_{month}"]
        assert table.ref == "A3:G203"
        assert table.tableStyleInfo.name == "TableStyleMedium2"
        assert sheet["G4"].value == "=SUM($E$4:E4)-SUM($F$4:F4)"
        assert sheet["G203"].value == "=SUM($E$4:E203)-SUM($F$4:F203)"

        validations = sheet.data_validations.dataValidation
        assert len(validations) == 1
        assert validations[0].formula1 == "Categories!$A$1:$A$8"
        assert str(validations[0].sqref) == "D4:D1000"

        conditional = list(sheet.conditional_formatting)
        assert len(conditional) == 1
        assert str(conditional[0]) == "<ConditionalFormatting F4:F203>"
        rule = sheet.conditional_formatting[conditional[0]][0]
        assert (rule.type, rule.operator, rule.formula) == ("cellIs", "greaterThan", ["400"])

    workbook.close()

    schema = inspect_schema(path)
    assert schema.month_sheets == MONTHS
    assert schema.header_rows == {month: 3 for month in MONTHS}
    assert schema.category_choices == CATEGORIES
    assert schema.category_validation_sources == ("Categories!$A$1:$A$8",)
    assert not schema.issues


def test_template_refuses_unsafe_replacement(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "synthetic_finance.xlsx"
    original = Workbook()
    original.active["A1"] = "synthetic sentinel"
    original.save(path)
    original.close()
    original_bytes = path.read_bytes()

    with pytest.raises(FileExistsError):
        _create_template()(path)

    cli = _load_cli()
    backup_dir = tmp_path / "backups"
    monkeypatch.setattr(cli, "BACKUP_DIR", backup_dir)
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO("REPLACE\n"))

    # A piped answer is not interactive confirmation.
    assert cli.main(["--output", str(path), "--replace"]) != 0
    assert path.read_bytes() == original_bytes
    assert not backup_dir.exists()


def test_template_backup_precedes_replacement(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import finance_workflow.template as template_module

    path = tmp_path / "synthetic_finance.xlsx"
    original = Workbook()
    original.active["A1"] = "synthetic sentinel"
    original.save(path)
    original.close()
    original_bytes = path.read_bytes()

    cli = _load_cli()
    backup_dir = tmp_path / "backups"
    monkeypatch.setattr(cli, "BACKUP_DIR", backup_dir)

    class InteractiveInput(io.StringIO):
        def isatty(self) -> bool:
            return True

    monkeypatch.setattr(cli.sys, "stdin", InteractiveInput("REPLACE\n"))
    create_template = template_module.create_finance_template
    observed_backup_before_write: list[bool] = []

    def check_backup_first(output_path: Path, *, replace_existing: bool = False) -> Path:
        backups = list(backup_dir.glob("synthetic_finance-*.xlsx"))
        observed_backup_before_write.append(len(backups) == 1 and backups[0].read_bytes() == original_bytes)
        return create_template(output_path, replace_existing=replace_existing)

    monkeypatch.setattr(template_module, "create_finance_template", check_backup_first)

    assert cli.main(["--output", str(path), "--replace"]) == 0
    assert observed_backup_before_write == [True]
    assert path.read_bytes() != original_bytes
    assert len(list(backup_dir.glob("synthetic_finance-*.xlsx"))) == 1
    assert inspect_schema(path).month_sheets == MONTHS


def test_cli_rejects_statement_and_directory_outputs(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cli = _load_cli()
    statement = tmp_path / "statement.pdf"
    directory = tmp_path / "output-directory"
    directory.mkdir()

    assert cli.main(["--output", str(statement)]) != 0
    assert cli.main(["--output", str(directory)]) != 0
    assert "output" in capsys.readouterr().err.lower()
    assert not statement.exists()


def test_cli_launches_from_outside_repository(tmp_path: Path) -> None:
    script_path = Path(__file__).parents[1] / "scripts" / "create_finance_template.py"
    output = tmp_path / "synthetic_finance.xlsx"

    result = subprocess.run(
        [sys.executable, str(script_path), "--output", str(output)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert inspect_schema(output).month_sheets == MONTHS
