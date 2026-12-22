from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from finance_workflow.api import __main__ as api_main
from finance_workflow.api.app import create_app
from tests.fixtures.workbooks import create_supported_workbook


def _web_dist(tmp_path: Path) -> Path:
    dist = tmp_path / "web_dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><title>Finance</title>", encoding="utf-8")
    return dist


def _client(tmp_path: Path, web_dist: Path, host: str = "127.0.0.1:8765") -> TestClient:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    return TestClient(create_app(workbook, tmp_path / "cache.sqlite3", web_dist=web_dist), base_url=f"http://{host}")


def test_built_app_is_served_from_api_origin(tmp_path: Path) -> None:
    client = _client(tmp_path, _web_dist(tmp_path))

    page = client.get("/")

    assert page.status_code == 200
    assert "Finance" in page.text
    assert client.get("/api/v1/health").json()["status"] == "ok"


def test_missing_build_serves_no_ui(tmp_path: Path) -> None:
    client = _client(tmp_path, tmp_path / "no_such_dist")

    assert client.get("/").status_code == 404
    assert client.get("/api/v1/health").status_code == 200


def test_api_guards_unchanged_when_ui_is_served(tmp_path: Path) -> None:
    dist = _web_dist(tmp_path)
    foreign = _client(tmp_path, dist, host="evil.example")

    read = foreign.get("/api/v1/transactions")
    assert read.status_code == 403
    assert read.json()["code"] == "host_not_allowed"

    local = _client(tmp_path, dist)
    write = local.post("/api/v1/workbook/refresh", headers={"Origin": "http://evil.example"})
    assert write.status_code == 403
    assert write.json()["code"] == "origin_not_allowed"
    same_origin = local.post("/api/v1/workbook/refresh", headers={"Origin": "http://127.0.0.1:8765"})
    assert same_origin.status_code == 200


def test_cli_still_rejects_non_loopback_bind(monkeypatch, capsys) -> None:
    monkeypatch.setattr(sys, "argv", ["finance_workflow.api", "--workbook", "w.xlsx", "--host", "0.0.0.0"])

    with pytest.raises(SystemExit) as exc:
        api_main.main()

    assert exc.value.code == 2
    assert "--host" in capsys.readouterr().err
