"""A rule or model output on an import row is a suggestion, never an owner decision."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

import finance_workflow.operations as operations_module
from finance_workflow.api.app import create_app
from finance_workflow.classification import build_reviewed_dataset
from finance_workflow.models import ClassificationSuggestion, ParsedTransaction, StatementParseResult
from finance_workflow.operations import preview_import
from finance_workflow.workbook import read_snapshot
from tests.fixtures.classification import synthetic_evaluation_dataset
from tests.fixtures.workbooks import create_supported_workbook


_TAXONOMY = (
    ("purpose", "purpose", "Purpose", None, True),
    ("purpose_food", "purpose", "Food", "purpose", True),
    ("purpose_rent", "purpose", "Rent", "purpose", True),
    ("tag_essential", "tag", "Essential", None, True),
)


def _workbook(path: Path, *, aliases: tuple = (), labels: tuple = ()) -> Path:
    workbook_path = create_supported_workbook(path)
    book = load_workbook(workbook_path)

    def fill(sheet_name: str, table: str, rows: tuple, width: str) -> None:
        sheet = book[sheet_name]
        for row in rows:
            sheet.append(list(row))
        sheet.tables[table].ref = f"A1:{width}{len(rows) + 1}"

    fill("Taxonomy", "TaxonomyTable", _TAXONOMY, "E")
    if aliases:
        fill("Merchants", "MerchantsTable", (("merchant_test", "Synthetic Merchant", True),), "C")
        fill("Merchant Aliases", "MerchantAliasesTable", aliases, "E")
    if labels:
        fill("Transaction Labels", "TransactionLabelsTable", labels, "E")
    book.save(workbook_path)
    book.close()
    return workbook_path


def _statement_rows(monkeypatch, *descriptions: str) -> None:
    rows = tuple(
        ParsedTransaction(
            timestamp=datetime(2026, 1, 10 + index, 9, 0),
            description=description,
            status="Completed",
            paid_in=None,
            withdrawn=5.0 + index,
            balance=None,
            receipt_number=f"R-SUGGEST-{index}",
        )
        for index, description in enumerate(descriptions)
    )
    monkeypatch.setattr(operations_module, "parse_statement",
                        lambda *args, **kwargs: StatementParseResult(accepted_transactions=rows))


def _single_class_dataset() -> pd.DataFrame:
    dataset = synthetic_evaluation_dataset()
    return dataset[dataset["purpose_leaf_id"] == "purpose_food"].reset_index(drop=True)


def _sparse_dataset() -> pd.DataFrame:
    dataset = synthetic_evaluation_dataset()
    rent = dataset[dataset["purpose_leaf_id"] == "purpose_rent"].head(1)
    return pd.concat([dataset[dataset["purpose_leaf_id"] == "purpose_food"], rent]).reset_index(drop=True)


_FULL = synthetic_evaluation_dataset
_CASES = {
    "no approved labels": (None, (), "synthetic food groceries supermarket produce meals purchase"),
    "one class only": (_single_class_dataset, (), "synthetic food groceries supermarket produce meals purchase"),
    "unseen text": (_FULL, (), "zzqx unrelated wording"),
    "sparse class": (_sparse_dataset, (), "synthetic rent housing apartment lease landlord"),
    "ambiguous alias": (_FULL, (
        ("alias_a", "merchant_test", "synthetic shop", "prefix", True),
        ("alias_b", "merchant_test", "synthetic shop counter", "prefix", True),
    ), "Synthetic Shop Counter 4"),
    "supported purpose": (_FULL, (), "synthetic food groceries supermarket produce meals purchase"),
}


def _assert_no_owner_approval(fields: dict) -> None:
    # A suggestion has no review state to carry; no field may claim approval.
    assert "review_status" not in fields and "owner_approved" not in fields
    assert "owner-approved" not in [value for key, value in fields.items() if key != "rationale"]


@pytest.mark.parametrize("case", sorted(_CASES))
def test_import_preview_returns_pending_suggestion_or_abstention(tmp_path: Path, monkeypatch, case: str) -> None:
    dataset_factory, aliases, description = _CASES[case]
    workbook = _workbook(tmp_path / "ledger.xlsx", aliases=aliases)
    if dataset_factory is not None:
        monkeypatch.setattr(operations_module, "build_reviewed_dataset", lambda _snapshot: dataset_factory())
    _statement_rows(monkeypatch, description)

    proposal = preview_import(tmp_path / "statement.pdf", workbook).row_proposals[0]

    assert proposal.classification is None
    assert (proposal.suggestion is None) != (proposal.abstention_reason is None)
    if proposal.suggestion is not None:
        _assert_no_owner_approval(asdict(proposal.suggestion))
    else:
        assert 0 < len(proposal.abstention_reason) <= 300
    if case == "supported purpose":
        assert proposal.suggestion is not None
        assert proposal.suggestion.assignment_method == "model"
        assert proposal.suggestion.purpose_leaf_id == "purpose_food"
    if case == "no approved labels":
        assert proposal.suggestion is None


def test_unambiguous_alias_gives_rule_suggestion_without_purpose(tmp_path: Path, monkeypatch) -> None:
    workbook = _workbook(tmp_path / "ledger.xlsx", aliases=(("alias_a", "merchant_test", "synthetic shop", "prefix", True),))
    _statement_rows(monkeypatch, "Synthetic Shop 12")

    proposal = preview_import(tmp_path / "statement.pdf", workbook).row_proposals[0]

    s = proposal.suggestion
    assert isinstance(s, ClassificationSuggestion)
    assert s.assignment_method == "approved_rule" and s.merchant_id == "merchant_test" and s.purpose_leaf_id is None
    assert proposal.abstention_reason is None
    assert proposal.classification is None


def test_include_suggestions_false_skips_the_model(tmp_path: Path, monkeypatch) -> None:
    workbook = _workbook(tmp_path / "ledger.xlsx")
    monkeypatch.setattr(operations_module, "fit_local_classifiers",
                        lambda *args, **kwargs: pytest.fail("model must not be fitted"))
    _statement_rows(monkeypatch, "Synthetic anything")

    proposal = preview_import(tmp_path / "statement.pdf", workbook, include_suggestions=False).row_proposals[0]

    assert proposal.suggestion is None and proposal.classification is None


def test_model_fitted_once_per_preview(tmp_path: Path, monkeypatch) -> None:
    workbook = _workbook(tmp_path / "ledger.xlsx")
    monkeypatch.setattr(operations_module, "build_reviewed_dataset", lambda _snapshot: synthetic_evaluation_dataset())
    real_fit = operations_module.fit_local_classifiers
    calls = 0

    def counting_fit(*args, **kwargs):
        nonlocal calls
        calls += 1
        return real_fit(*args, **kwargs)

    monkeypatch.setattr(operations_module, "fit_local_classifiers", counting_fit)
    _statement_rows(monkeypatch, "Synthetic one", "Synthetic two", "Synthetic three")

    preview = preview_import(tmp_path / "statement.pdf", workbook)

    assert len(preview.row_proposals) == 3
    assert calls == 1


def test_training_uses_owner_approved_labels_only(tmp_path: Path) -> None:
    labels = (
        ("tx-jan-salary", "purpose", "purpose_rent", "manual", "pending"),
        ("tx-jan-groceries", "purpose", "purpose_food", "manual", "owner-approved"),
        ("tx-feb-rent", "purpose", "purpose_rent", "migration", "legacy"),
    )
    workbook = _workbook(tmp_path / "ledger.xlsx", labels=labels)

    dataset = build_reviewed_dataset(read_snapshot(workbook))

    assert dataset["transaction_id"].tolist() == ["tx-jan-groceries"]


def test_api_row_suggestion_comes_only_from_suggestion_field(tmp_path: Path, monkeypatch) -> None:
    workbook = _workbook(tmp_path / "ledger.xlsx", aliases=(("alias_a", "merchant_test", "synthetic shop", "prefix", True),))
    _statement_rows(monkeypatch, "Synthetic Shop 12", "zzqx unrelated wording")
    client = TestClient(create_app(workbook, tmp_path / "cache.sqlite3"), base_url="http://127.0.0.1",
                        headers={"Origin": "http://127.0.0.1"})

    response = client.post("/api/v1/imports/preview",
                           files={"statement": ("statement.pdf", b"%PDF-1.4 synthetic", "application/pdf")})

    assert response.status_code == 201
    rule_row, abstained_row = response.json()["rows"]
    assert rule_row["suggestion"]["assignment_method"] == "approved_rule"
    assert rule_row["suggestion"]["merchant_id"] == "merchant_test"
    assert rule_row["suggestion"]["pending"] is True
    assert rule_row["abstention_reason"] is None
    assert rule_row["decision"] is None
    assert abstained_row["suggestion"] is None
    assert abstained_row["abstention_reason"]
    assert abstained_row["decision"] is None


def _draft_preview(workbook: Path, purpose_name: str = "Transport"):
    from finance_workflow.models import ChangePreview, ImportDecision, RowProposal
    from finance_workflow.operations import resolve_import_decisions
    from finance_workflow.taxonomy import Merchant, TaxonomyNode, taxonomy_fingerprint
    from finance_workflow.taxonomy_additions import TaxonomyAdditions

    snapshot = read_snapshot(workbook)
    preview = ChangePreview(
        source_fingerprint=snapshot.fingerprint_sha256,
        taxonomy_fingerprint=taxonomy_fingerprint(snapshot.taxonomy_nodes, snapshot.merchant_aliases),
        row_proposals=(RowProposal("January", 0, after={
            "Date": datetime(2026, 1, 20), "Description": "Synthetic bus fare",
            "Income": None, "Expenses": 7.5, "Transaction ID": "draft-row-1",
        }),),
    )
    pid, mid = "purpose-" + "a" * 32, "merchant-" + "b" * 32
    additions = TaxonomyAdditions(
        nodes=(TaxonomyNode(pid, "purpose", purpose_name, None, True),),
        merchants=(Merchant(mid, "Synthetic Bus Co", True),),
    )
    return resolve_import_decisions(
        preview,
        [ImportDecision(transaction_id="draft-row-1", proposal_index=0, purpose_leaf_id=pid,
                        merchant_id=mid, owner_approved=True)],
        additions,
    ), pid, mid


def test_import_apply_writes_drafts_and_labels_atomically(tmp_path: Path) -> None:
    from finance_workflow.operations import apply_preview

    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    preview, pid, mid = _draft_preview(workbook)
    result = apply_preview(workbook, preview, confirmed=True)
    assert result.success, result.issues
    snap = read_snapshot(workbook)
    assert any(n.label_id == pid and n.display_name == "Transport" for n in snap.taxonomy_nodes)
    assert any(m.merchant_id == mid for m in snap.merchants)
    assert any(l.transaction_id == "draft-row-1" and l.label_id == pid for l in snap.transaction_labels)
    assert any(a.merchant_id == mid for a in snap.merchant_aliases)


def test_import_apply_rejects_invalid_draft_without_writing(tmp_path: Path) -> None:
    from finance_workflow.operations import apply_preview

    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    preview, _, _ = _draft_preview(workbook, purpose_name="=1+1")
    before = read_snapshot(workbook).fingerprint_sha256
    result = apply_preview(workbook, preview, confirmed=True)
    assert not result.success
    assert "invalid_name" in {i.code for i in result.issues}
    assert read_snapshot(workbook).fingerprint_sha256 == before


def _legacy_append_preview(workbook: Path, purpose_name: str):
    from finance_workflow.models import ChangePreview, RowProposal
    from finance_workflow.taxonomy import TaxonomyNode
    from finance_workflow.taxonomy_additions import TaxonomyAdditions

    return ChangePreview(
        source_fingerprint=read_snapshot(workbook).fingerprint_sha256,
        row_proposals=(RowProposal("January", 0, after={
            "Date": datetime(2026, 1, 20), "Description": "Synthetic legacy row",
            "Income": None, "Expenses": 7.5,
        }),),
        taxonomy_additions=TaxonomyAdditions(
            nodes=(TaxonomyNode("purpose-" + "f" * 32, "purpose", purpose_name, None, True),),
        ),
    )


def test_unclassified_apply_still_validates_staged_drafts(tmp_path: Path) -> None:
    from finance_workflow.operations import apply_preview

    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    before = read_snapshot(workbook).fingerprint_sha256
    result = apply_preview(workbook, _legacy_append_preview(workbook, "=1+1"), confirmed=True)
    assert not result.success
    assert "invalid_name" in {i.code for i in result.issues}
    assert read_snapshot(workbook).fingerprint_sha256 == before

    ok = apply_preview(workbook, _legacy_append_preview(workbook, "Transport"), confirmed=True)
    assert ok.success, ok.issues
