from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook
from fastapi.testclient import TestClient

from finance_workflow.api.app import create_app
from tests.fixtures.workbooks import create_supported_workbook


def _taxonomy_workbook(path: Path, extra_rows: tuple = ()) -> Path:
    workbook_path = create_supported_workbook(path)
    workbook = load_workbook(workbook_path)
    sheet = workbook["Taxonomy"]
    rows = (
        ("purpose_root", "purpose", "Household", None, True),
        ("purpose_food", "purpose", "Food", "purpose_root", True),
        ("flow_expense", "flow", "Expense", None, True),
        ("tag_essential", "tag", "Essential", None, True),
    ) + tuple(extra_rows)
    for row_index, values in enumerate(rows, start=2):
        for column, value in enumerate(values, start=1):
            sheet.cell(row_index, column, value)
    sheet.tables["TaxonomyTable"].ref = f"A1:E{len(rows) + 1}"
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


# Flow names deliberately avoid "Expense"/"Income"/... so nothing can be guessed from names.
_MAPPING_ROWS = (
    ("flow_out", "flow", "Outflow", None, True),
    ("flow_in", "flow", "Money in", None, True),
    ("flow_move", "flow", "Moved", None, True),
    ("flow_back", "flow", "Returned", None, True),
    ("flow_child", "flow", "Nested outflow", "flow_out", True),
    ("tag_child", "tag", "Nested tag", "tag_essential", True),
)
_MAPPING_PARAMS = {
    "period": "2026-01", "food_root_id": "purpose_root", "flow_expense": "flow_out",
    "flow_income": "flow_in", "flow_transfer": "flow_move", "flow_refund": "flow_back",
}


def _mapping_client(tmp_path: Path) -> TestClient:
    workbook = _taxonomy_workbook(tmp_path / "ledger.xlsx", _MAPPING_ROWS)
    client = TestClient(create_app(workbook, tmp_path / "cache.sqlite3"), base_url="http://127.0.0.1")
    assert client.post("/api/v1/workbook/refresh", headers={"Origin": "http://127.0.0.1"}).status_code == 200
    return client


def test_monthly_analytics_requires_explicit_mapping(tmp_path: Path) -> None:
    # Review Focus 2: no mapping means no share, never one guessed from names.
    client = _mapping_client(tmp_path)

    body = client.get("/api/v1/analytics/monthly", params={"period": "2026-01"}).json()

    assert body["food_share"]["suppressed_reason"] == "Mapping required: choose an active Purpose root for Food."
    assert body["food_share"]["gross_amount_share"] is None


def test_monthly_analytics_uses_selected_mapping(tmp_path: Path) -> None:
    client = _mapping_client(tmp_path)

    body = client.get("/api/v1/analytics/monthly", params=_MAPPING_PARAMS).json()

    assert body["food_share"]["suppressed_reason"] is None
    assert body["food_share"]["gross_amount_share"] is not None


def test_monthly_analytics_rejects_unknown_flow(tmp_path: Path) -> None:
    client = _mapping_client(tmp_path)

    body = client.get("/api/v1/analytics/monthly", params={**_MAPPING_PARAMS, "flow_refund": "flow_nope"}).json()

    assert body["food_share"]["suppressed_reason"] == "Every cash-flow semantic must map to an active Flow taxonomy node."


def test_monthly_analytics_missing_flow_is_reported(tmp_path: Path) -> None:
    client = _mapping_client(tmp_path)
    params = {key: value for key, value in _MAPPING_PARAMS.items() if key != "flow_income"}

    body = client.get("/api/v1/analytics/monthly", params=params).json()

    assert body["food_share"]["suppressed_reason"] == "Every cash-flow semantic must map to a non-empty active Flow ID."


def test_monthly_analytics_rejects_overlong_mapping_value(tmp_path: Path) -> None:
    client = _mapping_client(tmp_path)

    response = client.get("/api/v1/analytics/monthly", params={**_MAPPING_PARAMS, "food_root_id": "x" * 129})

    assert response.status_code == 422


def test_taxonomy_offers_only_root_flows_and_tags(tmp_path: Path) -> None:
    client = _mapping_client(tmp_path)

    body = client.get("/api/v1/taxonomy").json()

    flow_ids = [choice["id"] for choice in body["flow_choices"]]
    tag_ids = [choice["id"] for choice in body["tag_choices"]]
    assert "flow_child" not in flow_ids and "flow_out" in flow_ids
    assert "tag_child" not in tag_ids and "tag_essential" in tag_ids


def test_trends_endpoint_matches_python_trends(tmp_path: Path) -> None:
    from dataclasses import asdict

    from finance_workflow.trends import monthly_trends
    from finance_workflow.workbook import read_snapshot

    client = _mapping_client(tmp_path)
    snapshot = read_snapshot(tmp_path / "ledger.xlsx")

    response = client.get("/api/v1/analytics/trends")

    assert response.status_code == 200
    body = response.json()
    assert body["months"] == [asdict(month) for month in monthly_trends(snapshot.transactions)]
    assert body["unusual"] == []
    for month in body["months"]:
        sql = client.get("/api/v1/analytics/monthly", params={"period": month["period"]}).json()
        assert (sql["income_minor"], sql["expense_minor"]) == (month["income_minor"], month["expense_minor"])


def test_trends_endpoint_filters_by_category(tmp_path: Path) -> None:
    client = _mapping_client(tmp_path)

    body = client.get("/api/v1/analytics/trends", params={"category": "No such category"}).json()

    assert body == {"months": [], "unusual": []}


def test_trends_on_missing_workbook_is_the_documented_409(tmp_path: Path) -> None:
    import json

    client = TestClient(create_app(tmp_path / "missing.xlsx", tmp_path / "cache.sqlite3"), base_url="http://127.0.0.1")

    response = client.get("/api/v1/analytics/trends")

    assert response.status_code == 409
    assert response.json()["code"] == "workbook_unavailable"
    frozen = json.loads((Path(__file__).resolve().parents[2] / "finance_workflow/api/openapi.json").read_text())
    assert "409" in frozen["paths"]["/api/v1/analytics/trends"]["get"]["responses"]
