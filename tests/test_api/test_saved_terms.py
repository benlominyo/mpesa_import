from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from finance_workflow.api.app import create_app
from finance_workflow.guarded_write import WORKBOOK_LOCKED_MESSAGE, append_table_rows
from tests.fixtures.workbooks import create_supported_workbook

TAX = ("Label ID", "Dimension", "Display Name", "Parent ID", "Active")
LAB = ("Transaction ID", "Dimension", "Label ID", "Assignment Method", "Review Status")
TERMS = "/api/v1/taxonomy/terms"
DELETE = "/api/v1/taxonomy/terms/delete"


def _client(tmp_path: Path) -> tuple[TestClient, Path]:
    path = create_supported_workbook(tmp_path / "ledger.xlsx")
    book = load_workbook(path)
    for sheet, table, headers, rows in (
        ("Taxonomy", "TaxonomyTable", TAX, (
            ("food", "purpose", "Food", None, True), ("groceries", "purpose", "Groceries", "food", True),
            ("expense", "flow", "Expense", None, True), ("flow_tar", "flow", "tar", None, True))),
        ("Transaction Labels", "TransactionLabelsTable", LAB, (
            ("tx-jan-groceries", "purpose", "groceries", "manual", "owner-approved"),)),
    ):
        append_table_rows(book, sheet, table, headers, [dict(zip(headers, row)) for row in rows])
    book.save(path)
    app = create_app(path, tmp_path / "cache.sqlite3")
    return TestClient(app, base_url="http://127.0.0.1", headers={"Origin": "http://127.0.0.1"}), path


def _body(client: TestClient, dimension: str = "flow", term_id: str = "flow_tar", **changes) -> dict:
    fingerprint = client.get(TERMS).json()["source_fingerprint"]
    return {"confirmed": True, "source_fingerprint": fingerprint, "dimension": dimension, "term_id": term_id, **changes}


def test_list_then_delete_an_unused_term(tmp_path: Path) -> None:
    client, _ = _client(tmp_path)
    listed = client.get(TERMS).json()
    assert {"term_id": "flow_tar", "dimension": "flow", "name": "tar", "active": True,
            "row_count": 0, "has_children": False} in listed["items"]
    assert {t["name"]: t["row_count"] for t in listed["items"]}["Food › Groceries"] == 1

    done = client.post(DELETE, json=_body(client))

    assert (done.status_code, done.json()) == (200, {"cache_status": "current"})
    after = client.get(TERMS).json()
    assert "flow_tar" not in {t["term_id"] for t in after["items"]}
    assert after["source_fingerprint"] != listed["source_fingerprint"]
    assert [c["id"] for c in client.get("/api/v1/taxonomy").json()["flow_choices"]] == ["expense"]


def test_deleting_a_term_in_use_updates_the_index(tmp_path: Path) -> None:
    client, _ = _client(tmp_path)
    client.post("/api/v1/workbook/refresh")
    query = {"q": "groceries"}
    assert client.get("/api/v1/transactions", params=query).json()["items"][0]["purpose_path"] == "Food > Groceries"
    assert client.post(DELETE, json=_body(client, "purpose", "groceries")).status_code == 200
    assert client.get("/api/v1/transactions", params=query).json()["items"][0]["purpose_path"] is None


@pytest.mark.parametrize("change,status,code", [
    ({"term_id": "missing"}, 404, "term_not_found"),
    ({"dimension": "purpose", "term_id": "food"}, 409, "term_has_children"),
    ({"source_fingerprint": "0" * 64}, 409, "stale_change"),
])
def test_refusals_name_the_reason_and_write_nothing(tmp_path: Path, change, status, code) -> None:
    client, path = _client(tmp_path)
    before = path.read_bytes()
    refused = client.post(DELETE, json=_body(client, **change))
    assert (refused.status_code, refused.json()["code"]) == (status, code)
    assert path.read_bytes() == before


def test_open_workbook_is_refused(tmp_path: Path) -> None:
    client, path = _client(tmp_path)
    body = _body(client)
    path.with_name(f"~${path.name}").write_text("")
    refused = client.post(DELETE, json=body)
    assert (refused.status_code, refused.json()) == (
        409, {"code": "workbook_locked", "message": WORKBOOK_LOCKED_MESSAGE})


def test_invalid_workbook_is_refused_without_details(tmp_path: Path) -> None:
    client, path = _client(tmp_path)
    book = load_workbook(path)
    book["Transaction Labels"]["C2"] = "nowhere"
    book.save(path)
    refused = client.post(DELETE, json=_body(client))
    assert (refused.status_code, refused.json()["code"]) == (409, "change_rejected")
    assert "nowhere" not in refused.text


def test_delete_needs_confirmation_and_a_local_origin(tmp_path: Path) -> None:
    client, path = _client(tmp_path)
    before = path.read_bytes()
    assert client.post(DELETE, json=_body(client, confirmed=False)).status_code == 422
    foreign = client.post(DELETE, json=_body(client), headers={"Origin": "https://example.com"})
    assert (foreign.status_code, foreign.json()["code"]) == (403, "origin_not_allowed")
    assert path.read_bytes() == before
