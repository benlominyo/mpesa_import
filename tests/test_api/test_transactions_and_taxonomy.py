from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook
from fastapi.testclient import TestClient

from finance_workflow.api.app import create_app
from tests.fixtures.workbooks import create_supported_workbook


def _taxonomy_workbook(path: Path) -> Path:
    workbook_path = create_supported_workbook(path)
    workbook = load_workbook(workbook_path)
    sheet = workbook["Taxonomy"]
    rows = (
        ("purpose_root", "purpose", "Household", None, True),
        ("purpose_food", "purpose", "Food", "purpose_root", True),
        ("flow_expense", "flow", "Expense", None, True),
        ("tag_essential", "tag", "Essential", None, True),
    )
    for row_index, values in enumerate(rows, start=2):
        for column, value in enumerate(values, start=1):
            sheet.cell(row_index, column, value)
    sheet.tables["TaxonomyTable"].ref = "A1:E5"
    workbook["Merchants"].append(["merchant_market", "Synthetic Market", True])
    workbook["Merchants"].tables["MerchantsTable"].ref = "A1:C2"
    workbook.save(workbook_path)
    workbook.close()
    return workbook_path


def test_transactions_and_taxonomy_use_frozen_contract(tmp_path: Path) -> None:
    workbook = _taxonomy_workbook(tmp_path / "ledger.xlsx")
    client = TestClient(create_app(workbook, tmp_path / "cache.sqlite3"), base_url="http://127.0.0.1")

    assert client.post("/api/v1/workbook/refresh", headers={"Origin": "http://127.0.0.1"}).status_code == 200
    page = client.get("/api/v1/transactions", params={"period": "2026-01", "page_size": 10})
    taxonomy = client.get("/api/v1/taxonomy")

    assert page.status_code == 200
    assert page.json()["total"] == 2
    assert page.json()["items"][0]["transaction_id"] == "tx-jan-salary"
    assert set(page.json()["items"][0]) == {
        "transaction_id", "period", "date_iso", "description", "income_minor", "expense_minor",
        "purpose_path", "flow", "merchant", "tag_names", "review_status", "assignment_method",
        "exception_reason",
    }
    body = taxonomy.json()
    assert taxonomy.status_code == 200
    assert [node["label_id"] for node in body["purpose_tree"][0]["children"]] == ["purpose_food"]
    assert body["flow_choices"] == [{"id": "flow_expense", "display_name": "Expense"}]
    assert body["tag_choices"] == [{"id": "tag_essential", "display_name": "Essential"}]
    assert body["merchant_choices"] == [{"id": "merchant_market", "display_name": "Synthetic Market"}]


def test_invalid_query_does_not_echo_private_search_text(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    client = TestClient(create_app(workbook, tmp_path / "cache.sqlite3"), base_url="http://127.0.0.1")
    private_text = "synthetic-private-' OR 1=1 --"

    response = client.get("/api/v1/transactions", params={"page": 0, "q": private_text})

    assert response.status_code == 422
    assert response.json() == {"code": "invalid_request", "message": "Request parameters are invalid."}
    assert private_text not in response.text

def test_huge_page_number_is_rejected_not_500(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    client = TestClient(create_app(workbook, tmp_path / "cache.sqlite3"), base_url="http://127.0.0.1")
    assert client.post("/api/v1/workbook/refresh", headers={"Origin": "http://127.0.0.1"}).status_code == 200

    response = client.get("/api/v1/transactions", params={"page": 10**18})

    assert response.status_code == 422


def test_api_cluster_count_is_clusters_found(tmp_path: Path) -> None:
    from openpyxl import load_workbook as _load

    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    book = _load(workbook)
    sheet = book["January"]
    sheet.delete_rows(5, 2)
    for index in range(6):
        sheet.append(["January", "2026-01-05", "Synthetic Shop", "Food", None, 10.0, None, f"tx-same-{index}"])
    book.save(workbook)
    client = TestClient(create_app(workbook, tmp_path / "cache.sqlite3"), base_url="http://127.0.0.1")
    assert client.post("/api/v1/workbook/refresh", headers={"Origin": "http://127.0.0.1"}).status_code == 200

    body = client.get("/api/v1/analytics/monthly", params={"period": "2026-01"}).json()

    assert body["clusters"]["cluster_count"] == 1
