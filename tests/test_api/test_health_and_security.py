from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from finance_workflow.api.app import create_app
from finance_workflow.api.__main__ import validate_host
from tests.fixtures.workbooks import create_supported_workbook


def test_health_and_status_do_not_expose_workbook_path(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "private-ledger.xlsx")
    client = TestClient(create_app(workbook, tmp_path / "cache.sqlite3"), base_url="http://127.0.0.1")

    health = client.get("/api/v1/health")
    status = client.get("/api/v1/workbook/status")

    assert health.status_code == 200
    assert health.json() == {"status": "ok", "api_version": "0.3.0", "workbook_loaded": True}
    assert status.status_code == 200
    assert str(tmp_path) not in health.text + status.text


def test_api_rejects_invalid_mutation_and_origin(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    client = TestClient(create_app(workbook, tmp_path / "cache.sqlite3"), base_url="http://127.0.0.1")

    bad_origin = client.post("/api/v1/workbook/refresh", headers={"Origin": "https://attacker.example"})
    invalid_period = client.get("/api/v1/transactions", params={"period": "2026-99"})

    assert bad_origin.status_code == 403
    assert bad_origin.json() == {"code": "origin_not_allowed", "message": "Request origin is not allowed."}
    assert invalid_period.status_code == 422
    assert invalid_period.json() == {"code": "invalid_request", "message": "Request parameters are invalid."}


def test_mutation_requires_exact_same_origin_or_fixed_dev_origin(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    client = TestClient(create_app(workbook, tmp_path / "cache.sqlite3"), base_url="http://127.0.0.1:8765")

    missing_origin = client.post("/api/v1/workbook/refresh")
    other_loopback_port = client.post("/api/v1/workbook/refresh", headers={"Origin": "http://127.0.0.1:9876"})
    same_origin = client.post("/api/v1/workbook/refresh", headers={"Origin": "http://127.0.0.1:8765"})
    dev_origin = client.post("/api/v1/workbook/refresh", headers={"Origin": "http://127.0.0.1:5173"})

    assert missing_origin.status_code == 403
    assert missing_origin.json()["code"] == "origin_not_allowed"
    assert other_loopback_port.status_code == 403
    assert other_loopback_port.json()["code"] == "origin_not_allowed"
    assert same_origin.status_code == 200
    assert dev_origin.status_code == 200


def test_cli_rejects_non_loopback_host() -> None:
    try:
        validate_host("0.0.0.0")
    except ValueError as exc:
        assert str(exc) == "The API may bind only to a loopback address."
    else:
        raise AssertionError("non-loopback bind host was accepted")

import json

import pytest
from pydantic import ValidationError

from finance_workflow.api.schemas import AssignmentDecision


@pytest.mark.parametrize("path", [
    "/api/v1/health",
    "/api/v1/workbook/status",
    "/api/v1/transactions",
    "/api/v1/taxonomy",
])
def test_reads_reject_foreign_host(tmp_path: Path, path: str) -> None:
    workbook = create_supported_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")
    client = TestClient(create_app(workbook, tmp_path / "cache.sqlite3"), base_url="http://evil.example:8765")

    response = client.get(path)

    assert response.status_code == 403
    assert response.json()["code"] == "host_not_allowed"


def test_assignment_decision_requires_all_contract_fields() -> None:
    with pytest.raises(ValidationError):
        AssignmentDecision(transaction_id="t1", tag_ids=[], owner_approved=True)

    explicit = AssignmentDecision(
        transaction_id="t1", purpose_leaf_id=None, flow_id=None, tag_ids=[],
        merchant_id=None, owner_approved=False, duplicate_decision=None,
    )
    assert explicit.purpose_leaf_id is None


def _max_length(schema: dict) -> int | None:
    if "maxLength" in schema:
        return schema["maxLength"]
    for branch in schema.get("anyOf", []):
        found = _max_length(branch)
        if found is not None:
            return found
    return None


def test_openapi_matches_assignment_decision_bounds() -> None:
    spec = json.loads(Path("finance_workflow/api/openapi.json").read_text(encoding="utf-8"))
    props = spec["components"]["schemas"]["AssignmentDecision"]["properties"]

    for name in ("purpose_leaf_id", "flow_id", "merchant_id"):
        assert _max_length(props[name]) == 128
