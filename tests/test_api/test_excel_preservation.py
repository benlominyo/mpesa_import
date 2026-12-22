"""Integration gate: only a confirmed apply may change the workbook bytes."""

from __future__ import annotations

from pathlib import Path

from tests.test_api.test_import_review import _client, _create_preview


def _workbook(tmp_path: Path) -> Path:
    return tmp_path / "ledger.xlsx"


def _stage(client, body, duplicate: str) -> dict:
    response = client.put(
        f"/api/v1/imports/{body['preview_id']}/decisions",
        json={
            "source_fingerprint": body["source_fingerprint"],
            "taxonomy_fingerprint": body["taxonomy_fingerprint"],
            "decisions": [{
                "transaction_id": "import-row-1", "purpose_leaf_id": None, "flow_id": None,
                "tag_ids": [], "merchant_id": None, "owner_approved": False, "duplicate_decision": duplicate,
            }, {
                "transaction_id": "import-row-2", "purpose_leaf_id": "purpose_food", "flow_id": None,
                "tag_ids": [], "merchant_id": None, "owner_approved": True, "duplicate_decision": None,
            }],
        },
    )
    assert response.status_code == 200
    return response.json()


def test_preview_and_duplicate_skip_staging_leave_workbook_bytes_unchanged(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    before = _workbook(tmp_path).read_bytes()

    body = _create_preview(client)
    staged = _stage(client, body, "skip")

    assert staged["can_apply"] is True
    assert _workbook(tmp_path).read_bytes() == before


def test_cache_refresh_failure_leaves_workbook_bytes_unchanged(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    before = _workbook(tmp_path).read_bytes()

    def fail(*_args, **_kwargs):
        raise OSError("synthetic index failure")

    monkeypatch.setattr("finance_workflow.api.services.refresh_from_snapshot", fail)
    response = client.post("/api/v1/workbook/refresh")

    assert response.status_code == 503
    assert response.json()["code"] == "cache_refresh_failed"
    assert _workbook(tmp_path).read_bytes() == before


def test_stale_apply_leaves_edited_workbook_bytes_unchanged(tmp_path: Path, monkeypatch) -> None:
    from openpyxl import load_workbook

    client = _client(tmp_path, monkeypatch)
    body = _create_preview(client)
    _stage(client, body, "skip")
    book = load_workbook(_workbook(tmp_path))
    book["January"]["A101"] = "Synthetic outside edit"
    book.save(_workbook(tmp_path))
    edited = _workbook(tmp_path).read_bytes()

    response = client.post(f"/api/v1/imports/{body['preview_id']}/apply", json={
        "confirmed": True, "source_fingerprint": body["source_fingerprint"],
        "taxonomy_fingerprint": body["taxonomy_fingerprint"],
    })

    assert response.status_code == 409
    assert response.json()["code"] == "stale_preview"
    assert _workbook(tmp_path).read_bytes() == edited


def test_confirmed_apply_is_the_only_write(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    before = _workbook(tmp_path).read_bytes()
    body = _create_preview(client)
    _stage(client, body, "skip")

    response = client.post(f"/api/v1/imports/{body['preview_id']}/apply", json={
        "confirmed": True, "source_fingerprint": body["source_fingerprint"],
        "taxonomy_fingerprint": body["taxonomy_fingerprint"],
    })

    assert response.status_code == 200
    assert response.json()["included_count"] == 1
    assert response.json()["skipped_count"] == 1
    assert _workbook(tmp_path).read_bytes() != before


def test_second_apply_and_restage_report_consumed_not_stale(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    body = _create_preview(client)
    _stage(client, body, "skip")
    apply_body = {
        "confirmed": True, "source_fingerprint": body["source_fingerprint"],
        "taxonomy_fingerprint": body["taxonomy_fingerprint"],
    }
    assert client.post(f"/api/v1/imports/{body['preview_id']}/apply", json=apply_body).status_code == 200
    after_first = _workbook(tmp_path).read_bytes()

    again = client.post(f"/api/v1/imports/{body['preview_id']}/apply", json=apply_body)
    restage = client.put(f"/api/v1/imports/{body['preview_id']}/decisions", json={
        "source_fingerprint": body["source_fingerprint"],
        "taxonomy_fingerprint": body["taxonomy_fingerprint"], "decisions": [],
    })

    assert again.status_code == 409
    assert again.json()["code"] == "preview_consumed"
    assert restage.status_code == 409
    assert restage.json()["code"] == "preview_consumed"
    assert _workbook(tmp_path).read_bytes() == after_first
