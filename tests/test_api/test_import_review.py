from __future__ import annotations

import os
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from finance_workflow.api.app import create_app
from finance_workflow.models import ChangePreview, DuplicateCandidate, RowProposal, ValidationIssue
from finance_workflow.taxonomy import taxonomy_fingerprint
from finance_workflow.workbook import read_snapshot
from tests.fixtures.workbooks import create_supported_workbook


def _preview(workbook_path: Path) -> ChangePreview:
    snapshot = read_snapshot(workbook_path)
    return ChangePreview(
        source_fingerprint=snapshot.fingerprint_sha256,
        taxonomy_fingerprint=taxonomy_fingerprint(snapshot.taxonomy_nodes, snapshot.merchant_aliases),
        row_proposals=(RowProposal(
            "January", 0,
            after={
                "Date": datetime(2026, 1, 20), "Description": "Synthetic imported purchase",
                "Income": None, "Expenses": 7.5, "Transaction ID": "import-row-1",
            },
            duplicate_candidate=True,
        ), RowProposal(
            "January", 0,
            after={
                "Date": datetime(2026, 1, 21), "Description": "Synthetic included purchase",
                "Income": None, "Expenses": 9.0, "Transaction ID": "import-row-2",
            },
        )),
        duplicate_candidates=(DuplicateCandidate(None, "date, expense", 0),),
    )


def _client(tmp_path: Path, monkeypatch) -> TestClient:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    book = load_workbook(workbook)
    taxonomy = book["Taxonomy"]
    taxonomy.append(["purpose_food", "purpose", "Food", None, True])
    taxonomy.tables["TaxonomyTable"].ref = "A1:E2"
    book.save(workbook)
    book.close()
    app = create_app(workbook, tmp_path / "cache.sqlite3")
    monkeypatch.setattr("finance_workflow.api.services.preview_import", lambda _pdf, path: _preview(path))
    return TestClient(app, base_url="http://127.0.0.1", headers={"Origin": "http://127.0.0.1"})


def _create_preview(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/imports/preview",
        files={"statement": ("statement.pdf", b"%PDF-1.4 synthetic", "application/pdf")},
    )
    assert response.status_code == 201
    return response.json()


def test_unknown_preview_stale_source_and_invalid_row_id_are_rejected(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    unknown = client.get("/api/v1/imports/00000000-0000-0000-0000-000000000000")
    body = _create_preview(client)
    stale = client.put(
        f"/api/v1/imports/{body['preview_id']}/decisions",
        json={"source_fingerprint": "wrong", "taxonomy_fingerprint": body["taxonomy_fingerprint"], "decisions": []},
    )
    invalid_id = client.put(
        f"/api/v1/imports/{body['preview_id']}/decisions",
        json={
            "source_fingerprint": body["source_fingerprint"],
            "taxonomy_fingerprint": body["taxonomy_fingerprint"],
            "decisions": [{
                "transaction_id": "not-in-preview", "purpose_leaf_id": "purpose_food", "flow_id": None,
                "tag_ids": [], "merchant_id": None, "owner_approved": True, "duplicate_decision": None,
            }],
        },
    )

    assert unknown.status_code == 404
    assert unknown.json()["code"] == "preview_not_found"
    assert stale.status_code == 409
    assert stale.json()["code"] == "stale_preview"
    assert invalid_id.status_code == 422
    assert invalid_id.json()["code"] == "invalid_decision"
    invalid_taxonomy = client.put(
        f"/api/v1/imports/{body['preview_id']}/decisions",
        json={
            "source_fingerprint": body["source_fingerprint"],
            "taxonomy_fingerprint": body["taxonomy_fingerprint"],
            "decisions": [{
                "transaction_id": "import-row-2", "purpose_leaf_id": "unknown-purpose", "flow_id": None,
                "tag_ids": [], "merchant_id": None, "owner_approved": True, "duplicate_decision": None,
            }],
        },
    )
    assert invalid_taxonomy.status_code == 422
    assert invalid_taxonomy.json()["code"] == "invalid_decision"


def test_unset_duplicate_decision_blocks_can_apply(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    body = _create_preview(client)
    response = client.put(
        f"/api/v1/imports/{body['preview_id']}/decisions",
        json={
            "source_fingerprint": body["source_fingerprint"],
            "taxonomy_fingerprint": body["taxonomy_fingerprint"],
            "decisions": [{
                "transaction_id": "import-row-1", "purpose_leaf_id": "purpose_food", "flow_id": None,
                "tag_ids": [], "merchant_id": None, "owner_approved": True, "duplicate_decision": None,
            }, {
                "transaction_id": "import-row-2", "purpose_leaf_id": "purpose_food", "flow_id": None,
                "tag_ids": [], "merchant_id": None, "owner_approved": True, "duplicate_decision": None,
            }],
        },
    )

    assert response.status_code == 200
    assert response.json()["can_apply"] is False


def test_import_apply_rejects_stale_or_incomplete_preview(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    body = _create_preview(client)
    apply_body = {
        "confirmed": True,
        "source_fingerprint": body["source_fingerprint"],
        "taxonomy_fingerprint": body["taxonomy_fingerprint"],
    }

    incomplete = client.post(f"/api/v1/imports/{body['preview_id']}/apply", json=apply_body)
    stale_taxonomy = client.post(
        f"/api/v1/imports/{body['preview_id']}/apply",
        json={**apply_body, "taxonomy_fingerprint": "different-taxonomy"},
    )
    workbook = load_workbook(tmp_path / "ledger.xlsx")
    workbook["January"]["C4"] = "Synthetic workbook changed after preview"
    workbook.save(tmp_path / "ledger.xlsx")
    workbook.close()
    stale_workbook = client.post(f"/api/v1/imports/{body['preview_id']}/apply", json=apply_body)

    assert incomplete.status_code == 409
    assert incomplete.json()["code"] == "preview_incomplete"
    assert stale_taxonomy.status_code == 409
    assert stale_taxonomy.json()["code"] == "stale_preview"
    assert stale_workbook.status_code == 409
    assert stale_workbook.json()["code"] == "stale_preview"


def test_import_apply_omits_skipped_proposal(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    body = _create_preview(client)
    decisions = client.put(
        f"/api/v1/imports/{body['preview_id']}/decisions",
        json={
            "source_fingerprint": body["source_fingerprint"],
            "taxonomy_fingerprint": body["taxonomy_fingerprint"],
            "decisions": [{
                "transaction_id": "import-row-1", "purpose_leaf_id": None, "flow_id": None,
                "tag_ids": [], "merchant_id": None, "owner_approved": False, "duplicate_decision": "skip",
            }, {
                "transaction_id": "import-row-2", "purpose_leaf_id": "purpose_food", "flow_id": None,
                "tag_ids": [], "merchant_id": None, "owner_approved": True, "duplicate_decision": None,
            }],
        },
    )

    assert decisions.status_code == 200
    assert decisions.json()["rows"][0]["duplicate_decision"] == "skip"
    assert decisions.json()["can_apply"] is True
    applied = client.post(
        f"/api/v1/imports/{body['preview_id']}/apply",
        json={
            "confirmed": True,
            "source_fingerprint": body["source_fingerprint"],
            "taxonomy_fingerprint": body["taxonomy_fingerprint"],
        },
    )
    assert applied.status_code == 200
    assert applied.json()["included_count"] == 1
    assert applied.json()["skipped_count"] == 1
    snapshot = read_snapshot(tmp_path / "ledger.xlsx")
    descriptions = {item.description for item in snapshot.transactions}
    assert "Synthetic included purchase" in descriptions
    assert "Synthetic imported purchase" not in descriptions


def test_cache_refresh_failure_reports_applied_workbook_and_rebuild_required(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    body = _create_preview(client)
    staged = client.put(
        f"/api/v1/imports/{body['preview_id']}/decisions",
        json={
            "source_fingerprint": body["source_fingerprint"],
            "taxonomy_fingerprint": body["taxonomy_fingerprint"],
            "decisions": [{
                "transaction_id": "import-row-1", "purpose_leaf_id": None, "flow_id": None,
                "tag_ids": [], "merchant_id": None, "owner_approved": False, "duplicate_decision": "skip",
            }, {
                "transaction_id": "import-row-2", "purpose_leaf_id": "purpose_food", "flow_id": None,
                "tag_ids": [], "merchant_id": None, "owner_approved": True, "duplicate_decision": None,
            }],
        },
    )
    assert staged.status_code == 200
    monkeypatch.setattr(
        "finance_workflow.api.services.refresh_from_snapshot",
        lambda *args, **kwargs: (_ for _ in ()).throw(OSError("private cache path")),
    )

    response = client.post(
        f"/api/v1/imports/{body['preview_id']}/apply",
        json={
            "confirmed": True,
            "source_fingerprint": body["source_fingerprint"],
            "taxonomy_fingerprint": body["taxonomy_fingerprint"],
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "workbook_applied": True,
        "cache_status": "rebuild_required",
        "included_count": 1,
        "skipped_count": 1,
        "left_out_count": 0,
        "refresh_required": True,
    }
    assert "private cache path" not in response.text
    assert client.get("/api/v1/workbook/status").json()["cache_status"] == "rebuild_required"


def test_import_apply_on_a_locked_workbook_returns_409_workbook_locked(tmp_path: Path, monkeypatch) -> None:
    from finance_workflow.guarded_write import WORKBOOK_LOCKED_MESSAGE

    client = _client(tmp_path, monkeypatch)
    body = _create_preview(client)
    staged = client.put(
        f"/api/v1/imports/{body['preview_id']}/decisions",
        json={
            "source_fingerprint": body["source_fingerprint"],
            "taxonomy_fingerprint": body["taxonomy_fingerprint"],
            "decisions": [{
                "transaction_id": "import-row-1", "purpose_leaf_id": None, "flow_id": None,
                "tag_ids": [], "merchant_id": None, "owner_approved": False, "duplicate_decision": "skip",
            }, {
                "transaction_id": "import-row-2", "purpose_leaf_id": "purpose_food", "flow_id": None,
                "tag_ids": [], "merchant_id": None, "owner_approved": True, "duplicate_decision": None,
            }],
        },
    )
    assert staged.status_code == 200
    workbook = tmp_path / "ledger.xlsx"
    workbook.with_name(f"~${workbook.name}").touch()
    before = workbook.read_bytes()

    response = client.post(
        f"/api/v1/imports/{body['preview_id']}/apply",
        json={
            "confirmed": True,
            "source_fingerprint": body["source_fingerprint"],
            "taxonomy_fingerprint": body["taxonomy_fingerprint"],
        },
    )

    assert response.status_code == 409
    assert response.json() == {"code": "workbook_locked", "message": WORKBOOK_LOCKED_MESSAGE}
    assert workbook.read_bytes() == before


def test_api_errors_do_not_echo_financial_payload(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    private_text = "Synthetic private merchant 987654321"
    response = client.put(
        "/api/v1/imports/00000000-0000-0000-0000-000000000000/decisions",
        json={
            "source_fingerprint": "source", "taxonomy_fingerprint": "taxonomy",
            "decisions": [{
                "transaction_id": private_text, "purpose_leaf_id": "987654321", "flow_id": None,
                "tag_ids": [], "merchant_id": None, "owner_approved": False,
                "duplicate_decision": None,
            }],
        },
    )

    assert response.status_code == 404
    assert private_text not in response.text
    assert "987654321" not in response.text


def test_preview_upload_works_without_fchmod(tmp_path: Path, monkeypatch) -> None:
    # Windows has no os.fchmod; spooling the upload must not depend on it.
    client = _client(tmp_path, monkeypatch)
    monkeypatch.delattr(os, "fchmod", raising=False)

    body = _create_preview(client)

    assert body["preview_id"]


def test_pdf_upload_limit_is_enforced(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("finance_workflow.api.services.MAX_PDF_BYTES", 32)
    client = _client(tmp_path, monkeypatch)
    response = client.post(
        "/api/v1/imports/preview",
        files={"statement": ("large.pdf", b"%PDF-" + b"x" * 28, "application/pdf")},
    )

    assert response.status_code == 413
    assert response.json()["code"] == "upload_too_large"

def _put(client, body, decisions, new_entries=None):
    payload = {
        "source_fingerprint": body["source_fingerprint"],
        "taxonomy_fingerprint": body["taxonomy_fingerprint"],
        "decisions": decisions,
    }
    if new_entries is not None:
        payload["new_entries"] = new_entries
    return client.put(f"/api/v1/imports/{body['preview_id']}/decisions", json=payload)


def _draft_decision(tx_id: str, purpose_id: str, duplicate_decision=None) -> dict:
    return {
        "transaction_id": tx_id, "purpose_leaf_id": purpose_id, "flow_id": None,
        "tag_ids": [], "merchant_id": None, "owner_approved": True, "duplicate_decision": duplicate_decision,
    }


def test_decisions_accept_new_entries_and_echo_them(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    body = _create_preview(client)
    assert body["new_entries"] == []
    pid = "purpose-" + "c" * 32
    entry = {"id": pid, "dimension": "purpose", "display_name": "Transport", "parent_id": None}
    decisions = [_draft_decision("import-row-1", pid, "import"), _draft_decision("import-row-2", pid)]

    ok = _put(client, body, decisions, [entry])
    assert ok.status_code == 200
    assert ok.json()["can_apply"] is True
    assert ok.json()["new_entries"] == [entry]

    missing = _put(client, body, decisions)
    assert missing.status_code == 422
    assert missing.json()["code"] == "invalid_decision"


def test_invalid_or_parented_merchant_entry_is_rejected(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    body = _create_preview(client)
    bad_name = {"id": "purpose-" + "d" * 32, "dimension": "purpose", "display_name": "=1+1", "parent_id": None}
    parented = {"id": "merchant-" + "e" * 32, "dimension": "merchant", "display_name": "Shop", "parent_id": "purpose_food"}
    for entry in (bad_name, parented):
        response = _put(client, body, [], [entry])
        assert response.status_code == 422
        assert response.json()["code"] == "invalid_new_entry"


def test_apply_writes_draft_entry_and_its_label(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    body = _create_preview(client)
    pid = "purpose-" + "f" * 32
    entry = {"id": pid, "dimension": "purpose", "display_name": "Groceries", "parent_id": "purpose_food"}
    decisions = [_draft_decision("import-row-1", None, "skip") | {"owner_approved": False},
                 _draft_decision("import-row-2", pid)]
    staged = _put(client, body, decisions, [entry])
    assert staged.status_code == 200 and staged.json()["can_apply"] is True
    applied = client.post(f"/api/v1/imports/{body['preview_id']}/apply", json={
        "confirmed": True, "source_fingerprint": body["source_fingerprint"],
        "taxonomy_fingerprint": body["taxonomy_fingerprint"],
    })
    assert applied.status_code == 200 and applied.json()["included_count"] == 1
    snapshot = read_snapshot(tmp_path / "ledger.xlsx")
    node = next(n for n in snapshot.taxonomy_nodes if n.label_id == pid)
    assert (node.dimension, node.display_name, node.parent_id) == ("purpose", "Groceries", "purpose_food")
    assert ("import-row-2", "purpose", pid) in {
        (l.transaction_id, l.dimension, l.label_id) for l in snapshot.transaction_labels}


def test_import_choice_for_a_row_already_in_the_ledger_is_refused(tmp_path: Path, monkeypatch) -> None:
    # Importing it would fail Apply for the whole batch with a duplicate Transaction ID.
    client = _client(tmp_path, monkeypatch)
    book = load_workbook(tmp_path / "ledger.xlsx")
    book["January"]["H4"] = "import-row-1"
    book.save(tmp_path / "ledger.xlsx")
    body = _create_preview(client)

    response = _put(client, body, [_draft_decision("import-row-1", "purpose_food", "import"),
                                   _draft_decision("import-row-2", "purpose_food")])

    assert response.status_code == 422
    assert response.json()["code"] == "duplicate_in_ledger"
    assert "Skip" in response.json()["message"]


def _row(tx: str, **patch) -> dict:
    base = {"transaction_id": tx, "purpose_leaf_id": None, "flow_id": None, "tag_ids": [],
            "merchant_id": None, "owner_approved": False, "duplicate_decision": None}
    return {**base, **patch}


def _decide(client: TestClient, body: dict, decisions: list[dict]):
    return client.put(
        f"/api/v1/imports/{body['preview_id']}/decisions",
        json={"source_fingerprint": body["source_fingerprint"],
              "taxonomy_fingerprint": body["taxonomy_fingerprint"], "decisions": decisions},
    )


def test_left_out_duplicate_needs_no_choice(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    body = _create_preview(client)
    r = _decide(client, body, [_row("import-row-1", left_out=True),
                               _row("import-row-2", purpose_leaf_id="purpose_food", owner_approved=True)])
    assert r.status_code == 200
    assert r.json()["rows"][0]["left_out"] is True
    assert r.json()["rows"][1]["left_out"] is False
    assert r.json()["can_apply"] is True
    applied = client.post(f"/api/v1/imports/{body['preview_id']}/apply", json={
        "confirmed": True, "source_fingerprint": body["source_fingerprint"],
        "taxonomy_fingerprint": body["taxonomy_fingerprint"]})
    assert applied.status_code == 200
    out = applied.json()
    assert (out["included_count"], out["skipped_count"], out["left_out_count"]) == (1, 0, 1)
    descriptions = {t.description for t in read_snapshot(tmp_path / "ledger.xlsx").transactions}
    assert "Synthetic included purchase" in descriptions
    assert "Synthetic imported purchase" not in descriptions


def test_left_out_row_with_approval_is_rejected(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    body = _create_preview(client)
    r = _decide(client, body, [_row("import-row-2", purpose_leaf_id="purpose_food", owner_approved=True, left_out=True)])
    assert r.status_code == 422
    assert r.json()["message"] == "A left-out row cannot also receive an approved assignment or a duplicate choice."


def test_all_rows_left_out_cannot_apply(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    body = _create_preview(client)
    r = _decide(client, body, [_row("import-row-1", left_out=True), _row("import-row-2", left_out=True)])
    assert r.status_code == 200
    assert r.json()["can_apply"] is False


def test_left_out_flag_is_cleared_when_resent_false(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    body = _create_preview(client)
    assert _decide(client, body, [_row("import-row-1", left_out=True)]).json()["rows"][0]["left_out"] is True
    assert _decide(client, body, [_row("import-row-1", left_out=False)]).json()["rows"][0]["left_out"] is False


def test_withdrawn_approval_is_not_applied(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    body = _create_preview(client)
    skip = _row("import-row-1", duplicate_decision="skip")
    assert _decide(client, body, [skip, _row("import-row-2", purpose_leaf_id="purpose_food", owner_approved=True)]).json()["can_apply"] is True
    r = _decide(client, body, [skip, _row("import-row-2", purpose_leaf_id="purpose_food", owner_approved=False)])
    assert r.status_code == 200
    assert r.json()["can_apply"] is False
    assert not (r.json()["rows"][1]["decision"] or {}).get("owner_approved")


def _approved(tx: str, **patch) -> dict:
    return _row(tx, purpose_leaf_id="purpose_food", owner_approved=True, **patch)


def test_blockers_empty_when_can_apply(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    body = _create_preview(client)
    r = _decide(client, body, [_approved("import-row-1", duplicate_decision="import"), _approved("import-row-2")])
    assert r.json()["can_apply"] is True
    assert r.json()["blockers"] == []


def test_unapproved_row_is_listed_as_blocker(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    body = _create_preview(client)
    r = _decide(client, body, [_row("import-row-1", duplicate_decision="skip"), _row("import-row-2")])
    blockers = r.json()["blockers"]
    assert [(b["transaction_id"], b["code"]) for b in blockers] == [("import-row-2", "not_approved")]
    assert r.json()["can_apply"] is False


def test_undecided_duplicate_is_listed_as_blocker(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    body = _create_preview(client)
    r = _decide(client, body, [_approved("import-row-1"), _approved("import-row-2")])
    blockers = r.json()["blockers"]
    assert [(b["transaction_id"], b["code"]) for b in blockers] == [("import-row-1", "duplicate_undecided")]


def test_row_with_both_reasons_is_listed_once_per_reason(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    body = _create_preview(client)
    r = _decide(client, body, [_row("import-row-1"), _approved("import-row-2")])
    codes = sorted(b["code"] for b in r.json()["blockers"] if b["transaction_id"] == "import-row-1")
    assert codes == ["duplicate_undecided", "not_approved"]


def test_all_rows_left_out_gives_single_nothing_to_import(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    body = _create_preview(client)
    r = _decide(client, body, [_row("import-row-1", left_out=True), _row("import-row-2", left_out=True)])
    assert [(b["transaction_id"], b["code"]) for b in r.json()["blockers"]] == [(None, "nothing_to_import")]


def test_error_issue_is_listed_without_a_row(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    real = _preview

    def with_issue(path: Path) -> ChangePreview:
        return replace(real(path), issues=(ValidationIssue("bad_total", "Statement total does not match."),))

    monkeypatch.setattr("finance_workflow.api.services.preview_import", lambda _pdf, path: with_issue(path))
    body = _create_preview(client)
    r = _decide(client, body, [_approved("import-row-1", duplicate_decision="import"), _approved("import-row-2")])
    assert [(b["transaction_id"], b["code"]) for b in r.json()["blockers"]] == [(None, "error_issue")]
    assert r.json()["can_apply"] is False
