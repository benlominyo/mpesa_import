from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from finance_workflow import label_changes as label_changes_module
from finance_workflow.api.app import create_app
from finance_workflow.guarded_write import WORKBOOK_LOCKED_MESSAGE, append_table_rows
from finance_workflow.label_groups import LabelGroup
from tests.fixtures.workbooks import create_supported_workbook

TAX = ("Label ID", "Dimension", "Display Name", "Parent ID", "Active")
DRAFT = "tag-" + "a" * 32


def _client(tmp_path: Path, name: str = "ledger.xlsx") -> tuple[TestClient, Path]:
    path = create_supported_workbook(tmp_path / name)
    book = load_workbook(path)
    rows = (("food", "purpose", "Food", None, True), ("groceries", "purpose", "Groceries", "food", True),
            ("expense", "flow", "Expense", None, True))
    append_table_rows(book, "Taxonomy", "TaxonomyTable", TAX, [dict(zip(TAX, r)) for r in rows])
    book.save(path)
    app = create_app(path, tmp_path / "cache.sqlite3")
    return TestClient(app, base_url="http://127.0.0.1", headers={"Origin": "http://127.0.0.1"}), path


def _body(client, mode, changes=None, entries=None, fingerprints=None):
    g = client.get("/api/v1/ledger/groups").json()
    fp = fingerprints or (g["source_fingerprint"], g["taxonomy_fingerprint"])
    return {
        "mode": mode, "source_fingerprint": fp[0], "taxonomy_fingerprint": fp[1],
        "new_entries": entries or [],
        "label_changes": changes if changes is not None else [{
            "transaction_id": "tx-jan-groceries", "purpose_leaf_id": "groceries",
            "flow_id": "expense", "tag_ids": [], "merchant_id": None}],
    }


def test_groups_lists_needs_review_first_with_fingerprints(tmp_path: Path) -> None:
    client, _ = _client(tmp_path)
    body = client.get("/api/v1/ledger/groups").json()
    assert body["total"] == 3 and body["page"] == 1
    assert {g["status"] for g in body["items"]} == {"unlabeled"}
    assert body["source_fingerprint"] and body["taxonomy_fingerprint"]
    assert client.get("/api/v1/ledger/groups", params={"q": "RENT"}).json()["total"] == 1
    assert client.get("/api/v1/ledger/groups", params={"status": "bogus"}).status_code == 422


def test_check_then_apply_labels_group_and_refreshes_cache(tmp_path: Path) -> None:
    client, _ = _client(tmp_path)
    client.post("/api/v1/workbook/refresh")
    entries = [{"id": DRAFT, "dimension": "tag", "display_name": "Weekly", "parent_id": None}]
    changes = [{"transaction_id": "tx-jan-groceries", "purpose_leaf_id": "groceries",
                "flow_id": "expense", "tag_ids": [DRAFT], "merchant_id": None}]
    check = client.post("/api/v1/ledger/changes", json=_body(client, "check", changes, entries))
    assert check.status_code == 200
    assert check.json() | {"issues": []} == {
        "applied": False, "can_apply": True, "affected_transaction_count": 1, "new_entry_count": 1,
        "issues": [], "cache_status": "not_applicable"}
    done = client.post("/api/v1/ledger/changes", json=_body(client, "apply", changes, entries))
    assert done.status_code == 200
    assert done.json()["applied"] is True and done.json()["cache_status"] == "current"
    rows = client.get("/api/v1/transactions", params={"q": "groceries"}).json()["items"]
    assert rows[0]["purpose_path"] == "Food > Groceries"


def test_apply_stale_returns_409_and_writes_nothing(tmp_path: Path) -> None:
    client, path = _client(tmp_path)
    body = _body(client, "apply")
    book = load_workbook(path)
    book["January"]["C4"] = "Edited in Excel"
    book.save(path)
    before = path.read_bytes()
    r = client.post("/api/v1/ledger/changes", json=body)
    assert r.status_code == 409 and r.json()["code"] == "stale_change"
    assert path.read_bytes() == before
    check = client.post("/api/v1/ledger/changes", json=body | {"mode": "check"})
    assert check.status_code == 200 and check.json()["can_apply"] is False
    assert check.json()["issues"][0]["code"] == "stale_change"


def test_apply_with_invalid_draft_returns_409_change_rejected(tmp_path: Path) -> None:
    client, _ = _client(tmp_path)
    entries = [{"id": DRAFT, "dimension": "tag", "display_name": "=HYPERLINK(1)", "parent_id": None}]
    r = client.post("/api/v1/ledger/changes", json=_body(client, "apply", entries=entries))
    assert r.status_code == 409 and r.json()["code"] == "change_rejected"
    assert set(r.json()) == {"code", "message"}


def test_check_reports_issue_codes_without_private_text(tmp_path: Path) -> None:
    client, _ = _client(tmp_path)
    changes = [{"transaction_id": "tx-jan-groceries", "purpose_leaf_id": "nope",
                "flow_id": None, "tag_ids": [], "merchant_id": None}]
    r = client.post("/api/v1/ledger/changes", json=_body(client, "check", changes))
    assert r.status_code == 200 and r.json()["can_apply"] is False and r.json()["issues"]
    assert "Synthetic groceries" not in r.text


def test_mutation_without_origin_is_403(tmp_path: Path) -> None:
    client, _ = _client(tmp_path)
    body = _body(client, "check")
    r = client.post("/api/v1/ledger/changes", json=body, headers={"Origin": ""})
    assert r.status_code == 403


def test_check_reports_locked_workbook_and_apply_returns_409_without_writing(tmp_path: Path) -> None:
    client, path = _client(tmp_path)
    body = _body(client, "check")
    path.with_name(f"~${path.name}").touch()
    check = client.post("/api/v1/ledger/changes", json=body)
    assert check.status_code == 200 and check.json()["can_apply"] is False
    assert [(i["code"], i["severity"], i["message"]) for i in check.json()["issues"]] == [
        ("workbook_locked", "error", WORKBOOK_LOCKED_MESSAGE)]
    before = path.read_bytes()
    r = client.post("/api/v1/ledger/changes", json=body | {"mode": "apply"})
    assert r.status_code == 409
    assert r.json() == {"code": "workbook_locked", "message": WORKBOOK_LOCKED_MESSAGE}
    assert path.read_bytes() == before


def test_macro_enabled_workbook_is_reported_on_check_and_apply(tmp_path: Path) -> None:
    client, path = _client(tmp_path, "ledger.xlsm")
    body = _body(client, "check")
    check = client.post("/api/v1/ledger/changes", json=body)
    assert [i["code"] for i in check.json()["issues"]] == ["unsupported_feature"]
    assert check.json()["issues"][0]["message"] == "Macro-enabled workbooks (.xlsm) are not supported."
    before = path.read_bytes()
    r = client.post("/api/v1/ledger/changes", json=body | {"mode": "apply"})
    assert r.status_code == 409
    assert r.json() == {"code": "unsupported_feature", "message": "Macro-enabled workbooks (.xlsm) are not supported."}
    assert path.read_bytes() == before


def test_workbook_changed_inside_the_writer_lock_returns_409_stale_change(tmp_path: Path, monkeypatch) -> None:
    client, path = _client(tmp_path)
    body = _body(client, "apply")
    real_evaluate = label_changes_module._evaluate

    def evaluate_then_excel_saves(*args, **kwargs):
        result = real_evaluate(*args, **kwargs)
        book = load_workbook(path)
        book["January"]["C4"] = "Edited in Excel"
        book.save(path)
        return result

    monkeypatch.setattr(label_changes_module, "_evaluate", evaluate_then_excel_saves)
    r = client.post("/api/v1/ledger/changes", json=body)
    assert r.status_code == 409 and r.json()["code"] == "stale_change"
    assert load_workbook(path)["January"]["C4"].value == "Edited in Excel"


def test_needs_review_hides_labelled_groups_and_all_shows_them(tmp_path: Path) -> None:
    client, _ = _client(tmp_path)
    assert client.post("/api/v1/ledger/changes", json=_body(client, "apply")).status_code == 200
    needs = client.get("/api/v1/ledger/groups").json()
    every = client.get("/api/v1/ledger/groups", params={"status": "all"}).json()
    assert needs["total"] == 2 and "labeled" not in {g["status"] for g in needs["items"]}
    assert every["total"] == 3 and [g["status"] for g in every["items"]].count("labeled") == 1


def test_ledger_apply_cache_refresh_failure_reports_rebuild_required(tmp_path: Path, monkeypatch) -> None:
    client, path = _client(tmp_path)
    body = _body(client, "apply")
    monkeypatch.setattr(
        "finance_workflow.api.services.refresh_from_snapshot",
        lambda *args, **kwargs: (_ for _ in ()).throw(OSError("private cache path")),
    )
    r = client.post("/api/v1/ledger/changes", json=body)
    assert r.status_code == 200
    assert r.json()["applied"] is True and r.json()["cache_status"] == "rebuild_required"
    assert "private cache path" not in r.text
    assert client.get("/api/v1/workbook/status").json()["cache_status"] == "rebuild_required"


def test_groups_response_carries_every_transaction_id(tmp_path: Path, monkeypatch) -> None:
    client, _ = _client(tmp_path)
    ids = tuple(f"tx-{n}" for n in range(5003))
    big = LabelGroup(
        group_key="g" * 16, sample_description="Synthetic big", transaction_ids=ids, count=len(ids),
        income_minor=0, expense_minor=0, first_date_iso="", last_date_iso="", status="unlabeled",
        purpose_leaf_id=None, flow_id=None, merchant_id=None, tag_ids=(), mixed=False,
        suggestion=None, abstention_reason=None, bulk_labelable=True,
    )
    monkeypatch.setattr("finance_workflow.api.services.build_label_groups", lambda snapshot: ((big,), 0))
    r = client.get("/api/v1/ledger/groups")
    assert r.status_code == 200
    assert r.json()["items"][0]["transaction_ids"] == list(ids)


def test_groups_mark_the_no_description_group_not_bulk_labelable(tmp_path: Path) -> None:
    client, path = _client(tmp_path)
    book = load_workbook(path)
    book["January"]["C4"] = "***"  # no letters or digits: normalizes to empty
    book.save(path)
    items = client.get("/api/v1/ledger/groups").json()["items"]
    assert {g["sample_description"]: g["bulk_labelable"] for g in items}[""] is False
    assert all(g["bulk_labelable"] for g in items if g["sample_description"])


def _edit_body(client, mode, edits, changes=()):
    body = _body(client, mode, list(changes))
    body["field_edits"] = edits
    return body


GROCERIES_EDIT = {"transaction_id": "tx-jan-groceries", "date_iso": "2026-01-06",
                  "description": "Synthetic market", "income_minor": None, "expense_minor": 9900}


def test_check_then_apply_field_edit_refreshes_index(tmp_path: Path) -> None:
    client, _ = _client(tmp_path)
    client.post("/api/v1/workbook/refresh")
    check = client.post("/api/v1/ledger/changes", json=_edit_body(client, "check", [GROCERIES_EDIT])).json()
    assert check["can_apply"] and check["affected_transaction_count"] == 1
    applied = client.post("/api/v1/ledger/changes", json=_edit_body(client, "apply", [GROCERIES_EDIT]))
    assert applied.status_code == 200 and applied.json()["applied"] and applied.json()["cache_status"] == "current"
    rows = client.get("/api/v1/transactions", params={"q": "market"}).json()["items"]
    assert [(r["description"], r["expense_minor"]) for r in rows] == [("Synthetic market", 9900)]


def test_field_edit_out_of_period_is_a_check_issue(tmp_path: Path) -> None:
    client, _ = _client(tmp_path)
    body = _edit_body(client, "check", [{**GROCERIES_EDIT, "date_iso": "2026-02-06"}])
    check = client.post("/api/v1/ledger/changes", json=body)
    assert check.status_code == 200
    assert not check.json()["can_apply"]
    assert [i["code"] for i in check.json()["issues"]] == ["date_outside_sheet_period"]


def test_field_edit_unparseable_date_is_invalid_request(tmp_path: Path) -> None:
    client, _ = _client(tmp_path)
    body = _edit_body(client, "check", [{**GROCERIES_EDIT, "date_iso": "2026-02-30"}])
    response = client.post("/api/v1/ledger/changes", json=body)
    assert response.status_code == 422 and response.json()["code"] == "invalid_request"


def test_field_edit_response_has_no_private_text(tmp_path: Path) -> None:
    client, _ = _client(tmp_path)
    body = _edit_body(client, "check", [{**GROCERIES_EDIT, "description": "=Secretvalue"}])
    response = client.post("/api/v1/ledger/changes", json=body)
    assert "Secretvalue" not in response.text
    assert [i["code"] for i in response.json()["issues"]] == ["invalid_description"]


def test_affected_count_spans_labels_and_edits(tmp_path: Path) -> None:
    client, _ = _client(tmp_path)
    rent = {**GROCERIES_EDIT, "transaction_id": "tx-feb-rent", "date_iso": "2026-02-02", "description": "Synthetic rent"}
    changes = [{"transaction_id": "tx-jan-groceries", "purpose_leaf_id": "groceries",
                "flow_id": None, "tag_ids": [], "merchant_id": None}]
    check = client.post("/api/v1/ledger/changes", json=_edit_body(client, "check", [rent], changes)).json()
    assert check["affected_transaction_count"] == 2


def test_request_without_field_edits_still_valid(tmp_path: Path) -> None:
    client, _ = _client(tmp_path)
    body = _body(client, "check")
    assert "field_edits" not in body
    assert client.post("/api/v1/ledger/changes", json=body).status_code == 200
