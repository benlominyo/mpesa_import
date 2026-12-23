from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook

from finance_workflow.api import services as services_module
from finance_workflow.api.services import FinanceApiService
from tests.fixtures.workbooks import create_supported_workbook


def _counting(monkeypatch) -> list[int]:
    calls = [0]
    real = services_module.read_snapshot

    def wrapper(path):
        calls[0] += 1
        return real(path)

    monkeypatch.setattr(services_module, "read_snapshot", wrapper)
    return calls


def test_snapshot_is_reused_while_workbook_unchanged(tmp_path: Path, monkeypatch) -> None:
    service = FinanceApiService(create_supported_workbook(tmp_path / "w.xlsx"), tmp_path / "i.sqlite3")
    calls = _counting(monkeypatch)
    service.status()
    service.status()
    service.snapshot()
    assert calls[0] == 1


def test_snapshot_rereads_after_file_changes(tmp_path: Path, monkeypatch) -> None:
    path = create_supported_workbook(tmp_path / "w.xlsx")
    service = FinanceApiService(path, tmp_path / "i.sqlite3")
    calls = _counting(monkeypatch)
    first = service.status().fingerprint
    book = load_workbook(path)
    book["January"]["A101"] = "Synthetic outside edit"
    book.save(path)
    second = service.status().fingerprint
    assert calls[0] == 2
    assert first != second


def test_missing_workbook_is_not_cached(tmp_path: Path) -> None:
    path = tmp_path / "w.xlsx"
    service = FinanceApiService(path, tmp_path / "i.sqlite3")
    assert service.status().ready is False
    assert service.status().ready is False
    create_supported_workbook(path)
    assert service.status().ready is True
