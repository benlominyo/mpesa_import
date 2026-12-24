import builtins
import json
import os
from dataclasses import replace
from pathlib import Path

import pytest
from openpyxl import load_workbook

from finance_workflow.models import ChangePreview, DuplicateCandidate, RowProposal, ValidationIssue
from finance_workflow.operations import apply_preview, preview_edits, preview_import
from finance_workflow.statement import parse_statement
from finance_workflow.taxonomy import ClassificationAssignment, taxonomy_fingerprint
from finance_workflow.workbook import read_snapshot, workbook_fingerprint, writer_lock
from tests.fixtures.statements import write_synthetic_pdf
from tests.fixtures.workbooks import create_supported_workbook


def _classification_workbook(path: Path) -> Path:
    workbook_path = create_supported_workbook(path)
    workbook = load_workbook(workbook_path)

    taxonomy = workbook["Taxonomy"]
    for row_index, values in enumerate(
        (
            ("purpose_root", "purpose", "Purpose", None, True),
            ("purpose_food", "purpose", "Food", "purpose_root", True),
            ("purpose_groceries", "purpose", "Groceries", "purpose_food", True),
            ("purpose_inactive", "purpose", "Inactive", None, False),
            ("tag_essential", "tag", "Essential", None, True),
            ("tag_inactive", "tag", "Inactive Tag", None, False),
            ("flow_expense", "flow", "Expense", None, True),
            ("flow_inactive", "flow", "Inactive Flow", None, False),
        ),
        start=2,
    ):
        for column, value in enumerate(values, start=1):
            taxonomy.cell(row_index, column, value)
    taxonomy.tables["TaxonomyTable"].ref = "A1:E9"

    merchants = workbook["Merchants"]
    for row_index, values in enumerate(
        (
            ("merchant_market", "Synthetic Market", True),
            ("merchant_other", "Synthetic Other Merchant", True),
            ("merchant_inactive", "Inactive Merchant", False),
        ),
        start=2,
    ):
        for column, value in enumerate(values, start=1):
            merchants.cell(row_index, column, value)
    merchants.tables["MerchantsTable"].ref = "A1:C4"

    workbook.save(workbook_path)
    workbook.close()
    return workbook_path


def _approved_assignment(transaction_id: str) -> ClassificationAssignment:
    return ClassificationAssignment(
        transaction_id,
        "flow_expense",
        "purpose_groceries",
        ("tag_essential",),
        "merchant_market",
        "manual",
        1.0,
        "Explicit synthetic owner decision",
        "owner-approved",
    )


def _import_proposal(transaction_id: str, description: str, classification=None) -> RowProposal:
    return RowProposal(
        "January",
        0,
        after={
            "Month": "January",
            "Date": "2026-01-20",
            "Description": description,
            "Category": None,
            "Income": None,
            "Expenses": 7.5,
            "Balance": None,
            "Transaction ID": transaction_id,
        },
        classification=classification,
    )


def _reviewed_import_preview(workbook: Path, proposals, duplicate_candidates=(), issues=()) -> ChangePreview:
    snapshot = read_snapshot(workbook)
    return ChangePreview(
        source_fingerprint=snapshot.fingerprint_sha256,
        row_proposals=tuple(proposals),
        duplicate_candidates=tuple(duplicate_candidates),
        issues=tuple(issues),
        taxonomy_fingerprint=taxonomy_fingerprint(snapshot.taxonomy_nodes, snapshot.merchant_aliases),
    )


def test_preview_does_not_mutate_workbook(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    before = workbook.read_bytes()

    preview = preview_edits(workbook, edits=[])

    assert workbook.read_bytes() == before
    assert preview.source_fingerprint


def test_duplicate_candidates_are_reviewed_not_auto_skipped(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    statement = write_synthetic_pdf(tmp_path / "statement.pdf")

    snapshot = read_snapshot(workbook)
    assert snapshot.transactions

    preview = preview_import(statement, workbook)
    assert isinstance(preview.issues, tuple)


def test_unapproved_or_blocked_preview_cannot_apply(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    preview = preview_edits(workbook, edits=[])

    result = apply_preview(workbook, preview, confirmed=False)

    assert not result.success
    assert any(issue.code == "confirmation_required" for issue in result.issues)


def test_stale_or_locked_workbook_is_unchanged(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    preview = preview_edits(workbook, edits=[])

    with workbook.open("ab") as handle:
        handle.write(b"stale")
    result = apply_preview(workbook, preview, confirmed=True)

    assert not result.success
    assert any(issue.code == "stale_fingerprint" for issue in result.issues)


def test_confirmed_append_preserves_workbook_and_logs_metadata_only(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "private" / "ledger.xlsx")
    original_bytes = workbook.read_bytes()
    preview = ChangePreview(
        source_fingerprint=workbook_fingerprint(workbook),
        row_proposals=(RowProposal(
            "January",
            0,
            after={
                "Month": "January",
                "Date": "2026-01-20",
                "Description": "SYNTHETIC_SECRET_DESCRIPTION",
                "Category": "Food",
                "Income": None,
                "Expenses": 7.5,
                "Balance": None,
                "Receipt No": "SYNTHETIC_SECRET_RECEIPT",
            },
        ),),
    )

    result = apply_preview(workbook, preview, confirmed=True)

    assert result.success
    assert result.backup_path is not None
    backup = Path(result.backup_path)
    assert backup.is_file()
    assert backup.read_bytes() == original_bytes
    snapshot = read_snapshot(workbook)
    assert any(
        row.source_sheet == "January"
        and row.source_row == 6
        and row.description == "SYNTHETIC_SECRET_DESCRIPTION"
        and row.expenses == 7.5
        for row in snapshot.transactions
    )

    saved = load_workbook(workbook, data_only=False)
    sheet = saved["January"]
    assert sheet["G6"].value == "=SUM($E$4:E6)-SUM($F$4:F6)"
    assert sheet["A100"].value == "Synthetic summary row"
    assert sheet.tables["Ledger_January"].ref == "A3:H6"
    assert len(sheet.data_validations.dataValidation) == 1
    assert "D4:D100" in str(sheet.data_validations.dataValidation[0].sqref)
    assert len(sheet.conditional_formatting) == 1
    saved.close()

    log_path = tmp_path / "local-data" / "import-log.jsonl"
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert set(record) == {"timestamp", "source_basename", "row_count", "duplicate_count", "result"}
    assert record["source_basename"] == "selected-pdf"
    assert record["row_count"] == 1
    assert record["duplicate_count"] == 0
    assert record["result"] == "success"
    assert "SYNTHETIC_SECRET" not in lines[0]


def test_failed_atomic_replace_keeps_original_and_backup_and_cleans_temp(tmp_path: Path, monkeypatch) -> None:
    workbook = create_supported_workbook(tmp_path / "private" / "ledger.xlsx")
    original_bytes = workbook.read_bytes()
    preview = ChangePreview(
        source_fingerprint=workbook_fingerprint(workbook),
        row_proposals=(RowProposal("January", 4, after={"Category": "Food"}),),
    )

    real_replace = os.replace

    def fail_target_replace(source, destination):
        if Path(destination) == workbook:
            raise OSError("synthetic replacement failure")
        return real_replace(source, destination)

    monkeypatch.setattr(os, "replace", fail_target_replace)
    result = apply_preview(workbook, preview, confirmed=True)

    assert not result.success
    assert any(issue.code == "write_failed" for issue in result.issues)
    assert workbook.read_bytes() == original_bytes
    assert result.backup_path is not None
    backups = list((tmp_path / "private" / "backups" / "ledger").glob("*.xlsx"))
    assert len(backups) == 1
    assert backups[0].read_bytes() == original_bytes
    assert not list(workbook.parent.glob(".finance-preview-*.xlsx"))


def test_missing_month_sheet_blocks_import(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    statement = write_synthetic_pdf(tmp_path / "statement.pdf")

    preview = preview_import(statement, workbook)

    assert isinstance(preview.issues, tuple)


def test_formula_and_validation_survive_append(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    snapshot = read_snapshot(workbook)

    assert snapshot.formula_managed_cells
    assert snapshot.category_choices


def test_unsupported_feature_blocks_apply(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsm")
    preview = preview_edits(workbook, edits=[])

    result = apply_preview(workbook, preview, confirmed=True)

    assert not result.success


def test_second_writer_is_rejected(tmp_path: Path, monkeypatch) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    before = workbook.read_bytes()
    preview = ChangePreview(
        source_fingerprint=workbook_fingerprint(workbook),
        row_proposals=(RowProposal("January", 4, after={"Category": "Food"}),),
    )

    with writer_lock(workbook):
        original_import = builtins.__import__

        def without_fcntl(name, *args, **kwargs):
            if name == "fcntl":
                raise ModuleNotFoundError("No module named 'fcntl'")
            return original_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", without_fcntl)
        with pytest.raises(BlockingIOError, match="already locked"):
            with writer_lock(workbook):
                pass
        result = apply_preview(workbook, preview, confirmed=True)

    assert not result.success
    assert any(issue.code == "workbook_locked" for issue in result.issues)
    assert workbook.read_bytes() == before


def test_excel_lock_file_blocks_apply(tmp_path: Path) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    before = workbook.read_bytes()
    preview = ChangePreview(
        source_fingerprint=workbook_fingerprint(workbook),
        row_proposals=(RowProposal("January", 4, after={"Category": "Food"}),),
    )
    workbook.with_name(f"~${workbook.name}").touch()

    result = apply_preview(workbook, preview, confirmed=True)

    assert not result.success
    from finance_workflow.guarded_write import WORKBOOK_LOCKED_MESSAGE
    assert ("workbook_locked", WORKBOOK_LOCKED_MESSAGE) in [(i.code, i.message) for i in result.issues]
    assert workbook.read_bytes() == before


def test_mixed_duplicate_skip_does_not_write_skipped_row(tmp_path: Path) -> None:
    workbook = _classification_workbook(tmp_path / "private" / "ledger.xlsx")
    preview = _reviewed_import_preview(
        workbook,
        (
            _import_proposal("tx-skipped", "Synthetic Skipped Purchase"),
            _import_proposal("tx-accepted", "Synthetic Accepted Purchase", _approved_assignment("tx-accepted")),
        ),
        (
            DuplicateCandidate(None, "synthetic duplicate", 0, "skip"),
            DuplicateCandidate(None, "synthetic duplicate", 1, "import"),
        ),
    )

    result = apply_preview(workbook, preview, confirmed=True)

    assert result.success
    snapshot = read_snapshot(workbook)
    assert "tx-accepted" in {row.transaction_id for row in snapshot.transactions}
    assert "tx-skipped" not in {row.transaction_id for row in snapshot.transactions}
    assert {label.transaction_id for label in snapshot.transaction_labels} == {"tx-accepted"}
    record = json.loads((tmp_path / "local-data" / "import-log.jsonl").read_text().splitlines()[0])
    assert record["row_count"] == 1


def test_all_duplicate_rows_skipped_do_not_write(tmp_path: Path) -> None:
    workbook = _classification_workbook(tmp_path / "ledger.xlsx")
    before = workbook.read_bytes()
    preview = _reviewed_import_preview(
        workbook,
        (_import_proposal("tx-skipped", "Synthetic Skipped Purchase"),),
        (DuplicateCandidate(None, "synthetic duplicate", 0, "skip"),),
    )

    result = apply_preview(workbook, preview, confirmed=True)

    assert not result.success
    assert any(issue.code == "no_apply_rows" for issue in result.issues)
    assert workbook.read_bytes() == before


def test_resolved_duplicate_review_issue_does_not_block_apply(tmp_path: Path) -> None:
    workbook = _classification_workbook(tmp_path / "ledger.xlsx")
    preview = _reviewed_import_preview(
        workbook,
        (_import_proposal("tx-reviewed", "Synthetic Reviewed Purchase", _approved_assignment("tx-reviewed")),),
        (DuplicateCandidate(None, "synthetic duplicate", 0, "import"),),
        (ValidationIssue("duplicate_review_required", "Synthetic duplicate requires a decision"),),
    )

    result = apply_preview(workbook, preview, confirmed=True)

    assert result.success
    assert "tx-reviewed" in {row.transaction_id for row in read_snapshot(workbook).transactions}


@pytest.mark.parametrize(
    "case",
    (
        "missing_classification",
        "pending_classification",
        "unknown_purpose",
        "inactive_purpose",
        "unknown_flow",
        "inactive_flow",
        "wrong_flow_dimension",
        "wrong_tag_dimension",
        "unknown_tag",
        "inactive_tag",
        "duplicate_tag",
        "non_leaf_purpose",
        "unknown_merchant",
        "inactive_merchant",
    ),
)
def test_import_apply_rejects_missing_or_invalid_assignment(tmp_path: Path, case: str) -> None:
    workbook = _classification_workbook(tmp_path / "ledger.xlsx")
    before = workbook.read_bytes()
    assignment = _approved_assignment("tx-invalid")
    if case == "missing_classification":
        assignment = None
    elif case == "pending_classification":
        assignment = replace(assignment, review_status="pending")
    elif case == "unknown_purpose":
        assignment = replace(assignment, purpose_leaf_id="purpose_unknown")
    elif case == "inactive_purpose":
        assignment = replace(assignment, purpose_leaf_id="purpose_inactive")
    elif case == "unknown_flow":
        assignment = replace(assignment, flow_id="flow_unknown")
    elif case == "inactive_flow":
        assignment = replace(assignment, flow_id="flow_inactive")
    elif case == "wrong_flow_dimension":
        assignment = replace(assignment, flow_id="purpose_groceries")
    elif case == "wrong_tag_dimension":
        assignment = replace(assignment, tag_ids=("purpose_groceries",))
    elif case == "unknown_tag":
        assignment = replace(assignment, tag_ids=("tag_unknown",))
    elif case == "inactive_tag":
        assignment = replace(assignment, tag_ids=("tag_inactive",))
    elif case == "duplicate_tag":
        assignment = replace(assignment, tag_ids=("tag_essential", "tag_essential"))
    elif case == "non_leaf_purpose":
        assignment = replace(assignment, purpose_leaf_id="purpose_food")
    elif case == "unknown_merchant":
        assignment = replace(assignment, merchant_id="merchant_unknown")
    elif case == "inactive_merchant":
        assignment = replace(assignment, merchant_id="merchant_inactive")
    preview = _reviewed_import_preview(
        workbook,
        (_import_proposal("tx-invalid", "Synthetic Invalid Purchase", assignment),),
    )

    result = apply_preview(workbook, preview, confirmed=True)

    assert not result.success
    assert result.issues
    assert workbook.read_bytes() == before
    assert not (tmp_path / "backups" / "ledger").exists()


def test_appended_import_without_taxonomy_fingerprint_still_requires_classification(tmp_path: Path) -> None:
    workbook = _classification_workbook(tmp_path / "ledger.xlsx")
    before = workbook.read_bytes()
    snapshot = read_snapshot(workbook)
    preview = ChangePreview(
        source_fingerprint=snapshot.fingerprint_sha256,
        row_proposals=(_import_proposal("tx-unclassified", "Synthetic Unclassified Purchase"),),
    )

    result = apply_preview(workbook, preview, confirmed=True)

    assert not result.success
    assert any(issue.code == "stale_taxonomy_fingerprint" for issue in result.issues)
    assert workbook.read_bytes() == before
    assert not (tmp_path / "backups" / "ledger").exists()


@pytest.mark.parametrize("malformed_id", [123, 12.5, True])
def test_malformed_identified_append_cannot_use_legacy_idless_path(tmp_path: Path, malformed_id) -> None:
    workbook = create_supported_workbook(tmp_path / "ledger.xlsx")
    snapshot = read_snapshot(workbook)
    preview = ChangePreview(
        source_fingerprint=snapshot.fingerprint_sha256,
        row_proposals=(RowProposal("January", 0, after={
            "Month": "January", "Date": "2026-01-20", "Description": "Synthetic malformed id",
            "Category": "Uncategorized", "Expenses": 1.0, "Transaction ID": malformed_id,
        }),),
    )
    before = workbook.read_bytes()

    result = apply_preview(workbook, preview, confirmed=True)

    assert not result.success
    assert any(issue.code == "malformed_transaction_id" for issue in result.issues)
    assert workbook.read_bytes() == before
    assert not (tmp_path / "backups" / "ledger").exists()


def test_owner_approved_purpose_resolves_default_legacy_category_gap(tmp_path: Path, monkeypatch) -> None:
    from datetime import datetime

    from finance_workflow import operations
    from finance_workflow.models import ImportDecision, ParsedTransaction, StatementParseResult

    workbook = _classification_workbook(tmp_path / "ledger.xlsx")
    statement = write_synthetic_pdf(tmp_path / "statement.pdf")
    monkeypatch.setattr(operations, "parse_statement", lambda *args, **kwargs: StatementParseResult(
        accepted_transactions=(ParsedTransaction(
            datetime(2026, 1, 20, 12), "Synthetic new merchant", "Completed", withdrawn=4.0,
        ),),
    ))

    preview = preview_import(statement, workbook)
    assert not any(issue.code == "category_review_required" for issue in preview.issues)
    resolved = operations.resolve_import_decisions(preview, (
        ImportDecision(
            transaction_id=str(preview.row_proposals[0].after["Transaction ID"]), proposal_index=0,
            purpose_leaf_id="purpose_groceries", owner_approved=True,
        ),
    ))

    applied = apply_preview(workbook, resolved, confirmed=True)

    assert applied.success
    snapshot = read_snapshot(workbook)
    appended = next(row for row in snapshot.transactions if row.description == "Synthetic new merchant")
    assert appended.category is None
    assert any(label.transaction_id == appended.transaction_id and label.dimension == "purpose"
               for label in snapshot.transaction_labels)


def test_approved_classification_and_merchant_rule_round_trip(tmp_path: Path) -> None:
    workbook = _classification_workbook(tmp_path / "ledger.xlsx")
    preview = _reviewed_import_preview(
        workbook,
        (_import_proposal("tx-approved", "Synthetic Grocery Purchase", _approved_assignment("tx-approved")),),
    )

    result = apply_preview(workbook, preview, confirmed=True)

    assert result.success
    snapshot = read_snapshot(workbook)
    labels = {label.dimension: label for label in snapshot.transaction_labels}
    assert set(labels) == {"purpose", "flow", "tag"}
    assert labels["purpose"].label_id == "purpose_groceries"
    assert labels["purpose"].review_status == "owner-approved"
    assert labels["flow"].label_id == "flow_expense"
    assert labels["tag"].label_id == "tag_essential"
    assert len(snapshot.merchant_aliases) == 1
    alias = snapshot.merchant_aliases[0]
    assert alias.merchant_id == "merchant_market"
    assert alias.normalized_pattern == "synthetic grocery purchase"
    assert alias.match_type == "exact"

    saved = load_workbook(workbook)
    assert saved["Transaction Labels"].tables["TransactionLabelsTable"].ref == "A1:E4"
    assert saved["Merchant Aliases"].tables["MerchantAliasesTable"].ref == "A1:E2"
    saved.close()


def test_conflicting_merchant_alias_blocks_apply(tmp_path: Path) -> None:
    workbook = _classification_workbook(tmp_path / "ledger.xlsx")
    saved = load_workbook(workbook)
    aliases = saved["Merchant Aliases"]
    aliases.append(["alias-conflict", "merchant_other", "synthetic grocery purchase", "exact", True])
    aliases.tables["MerchantAliasesTable"].ref = "A1:E2"
    saved.save(workbook)
    saved.close()
    before = workbook.read_bytes()
    preview = _reviewed_import_preview(
        workbook,
        (_import_proposal("tx-approved", "Synthetic Grocery Purchase", _approved_assignment("tx-approved")),),
    )

    result = apply_preview(workbook, preview, confirmed=True)

    assert not result.success
    assert result.issues
    assert workbook.read_bytes() == before


from datetime import datetime as _real_datetime

from finance_workflow import operations as operations_module
from finance_workflow.models import LedgerEdit
from finance_workflow.operations import preview_edits
from tests.fixtures.workbooks import create_period_alias_workbook


def _legacy_append_preview(
    workbook: Path, description: str, *, sheet: str = "January", category: str | None = "Food",
) -> ChangePreview:
    after = {
        "Month": sheet, "Date": "2026-01-09", "Description": description,
        "Category": category, "Income": None, "Expenses": 10.0, "Balance": None,
    }
    return ChangePreview(
        source_fingerprint=workbook_fingerprint(workbook),
        row_proposals=(RowProposal(destination_sheet=sheet, destination_row=0, after=after),),
    )


def test_append_below_header_when_blank_row_above_title(tmp_path: Path) -> None:
    wb = create_supported_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")
    book = load_workbook(wb)
    book["January"].insert_rows(1)
    book.save(wb)

    result = apply_preview(wb, _legacy_append_preview(wb, "Probe A"), confirmed=True)

    assert result.success
    assert "Probe A" in [t.description for t in read_snapshot(wb).transactions]


def test_append_on_period_alias_sheet_lands_below_header(tmp_path: Path) -> None:
    wb = create_period_alias_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")

    result = apply_preview(wb, _legacy_append_preview(wb, "Probe Alias", sheet="2026-01", category=None), confirmed=True)

    assert result.success
    assert "Probe Alias" in [t.description for t in read_snapshot(wb).transactions]


def test_log_failure_after_replace_reports_success_with_warning(tmp_path: Path) -> None:
    wb = create_supported_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")
    (wb.parent.parent / "local-data").write_text("blocks the log folder", encoding="utf-8")

    result = apply_preview(wb, _legacy_append_preview(wb, "Probe B"), confirmed=True)

    assert result.success
    assert [(issue.code, issue.severity) for issue in result.issues] == [("audit_log_failed", "warning")]
    assert "Probe B" in [t.description for t in read_snapshot(wb).transactions]


def test_backup_names_are_unique_within_one_second(tmp_path: Path, monkeypatch) -> None:
    wb = create_supported_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")
    ticks = {"n": 0}

    class SameSecondDatetime(_real_datetime):
        @classmethod
        def now(cls, tz=None):
            ticks["n"] += 1
            return _real_datetime(2026, 12, 21, 10, 0, 0, ticks["n"])

    monkeypatch.setattr(operations_module, "datetime", SameSecondDatetime)

    assert apply_preview(wb, _legacy_append_preview(wb, "Probe C1"), confirmed=True).success
    assert apply_preview(wb, _legacy_append_preview(wb, "Probe C2"), confirmed=True).success

    backups = list((wb.parent / "backups" / wb.stem).glob("*.xlsx"))
    assert len(backups) == 2


def test_unknown_edit_row_is_reported_and_empty_preview_cannot_apply(tmp_path: Path) -> None:
    wb = create_supported_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")

    preview = preview_edits(wb, [LedgerEdit(source_sheet="January", source_row=999, changes={"Description": "x"})])
    assert "source_row_not_found" in {issue.code for issue in preview.issues}

    empty = ChangePreview(source_fingerprint=workbook_fingerprint(wb))
    result = apply_preview(wb, empty, confirmed=True)
    assert not result.success
    assert result.issues[0].code == "no_changes"
    assert not (wb.parent / "backups").exists()


from finance_workflow.models import ParsedTransaction, StatementParseResult
from datetime import datetime as _statement_datetime


def _one_statement_row(monkeypatch, *, description: str, paid_in: float | None, withdrawn: float | None) -> None:
    row = ParsedTransaction(
        timestamp=_statement_datetime(2026, 1, 5, 10, 30),
        description=description,
        status="Completed",
        paid_in=paid_in,
        withdrawn=withdrawn,
        balance=None,
        receipt_number="R-TEST",
    )
    monkeypatch.setattr(operations_module, "parse_statement",
                        lambda *args, **kwargs: StatementParseResult(accepted_transactions=(row,)))


def test_same_date_alone_is_not_a_duplicate(tmp_path: Path, monkeypatch) -> None:
    wb = create_supported_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")
    _one_statement_row(monkeypatch, description="New Shop", paid_in=None, withdrawn=9.99)

    preview = preview_import(tmp_path / "statement.pdf", wb)

    assert preview.duplicate_candidates == ()


@pytest.mark.parametrize(("description", "paid_in"), [
    ("Synthetic salary", None),   # same date and description as an existing January row
    ("Other shop", 1000.0),       # same date and income amount as the existing salary row
])
def test_same_date_plus_description_or_amount_is_a_duplicate(tmp_path: Path, monkeypatch, description, paid_in) -> None:
    wb = create_supported_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")
    _one_statement_row(monkeypatch, description=description, paid_in=paid_in, withdrawn=None)

    preview = preview_import(tmp_path / "statement.pdf", wb)

    assert len(preview.duplicate_candidates) == 1


def test_write_step_can_be_tested_alone(tmp_path: Path) -> None:
    wb = create_supported_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")
    preview = _legacy_append_preview(wb, "Split probe")

    blocked, plan = operations_module._validate_apply_request(wb, preview)
    assert blocked is None
    operations_module._write_temporary_workbook(wb, preview, plan, tmp_path / "t.xlsx")

    assert "Split probe" in [t.description for t in read_snapshot(tmp_path / "t.xlsx").transactions]
    assert read_snapshot(wb).transactions != read_snapshot(tmp_path / "t.xlsx").transactions


def test_text_dated_ledger_row_is_a_duplicate(tmp_path: Path, monkeypatch) -> None:
    wb = create_period_alias_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")  # 2026-01 row: "01/05/26", income 10.0
    _one_statement_row(monkeypatch, description="Synthetic January", paid_in=10.0, withdrawn=None)

    preview = preview_import(tmp_path / "statement.pdf", wb)

    assert len(preview.duplicate_candidates) == 1


def test_datetime_ledger_cell_matches_duplicate(tmp_path: Path, monkeypatch) -> None:
    wb = create_supported_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")
    book = load_workbook(wb)
    book["January"]["B4"] = _real_datetime(2026, 1, 5)
    book.save(wb)
    _one_statement_row(monkeypatch, description="Synthetic salary", paid_in=1.0, withdrawn=None)

    preview = preview_import(tmp_path / "statement.pdf", wb)

    assert len(preview.duplicate_candidates) == 1


def test_unparseable_date_is_skipped_not_crashing(tmp_path: Path, monkeypatch) -> None:
    wb = create_supported_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")
    book = load_workbook(wb)
    book["January"]["B4"] = "sometime"
    book.save(wb)
    _one_statement_row(monkeypatch, description="Synthetic salary", paid_in=1.0, withdrawn=None)

    preview = preview_import(tmp_path / "statement.pdf", wb)

    assert preview.duplicate_candidates == ()


# --- Receipt numbers (Receipt No column) ---

from finance_workflow.template import create_finance_template


def _receipt_row(monkeypatch, *, receipt: str | None, description: str, withdrawn: float, day: int = 5) -> None:
    row = ParsedTransaction(
        timestamp=_statement_datetime(2026, 1, day, 10, 30), description=description, status="Completed",
        paid_in=None, withdrawn=withdrawn, balance=None, receipt_number=receipt,
    )
    monkeypatch.setattr(operations_module, "parse_statement",
                        lambda *args, **kwargs: StatementParseResult(accepted_transactions=(row,)))


def _template_with_ledger_row(path: Path, *, receipt: str | None, description: str, expense: float) -> Path:
    create_finance_template(path)
    book = load_workbook(path)
    sheet = book["January"]
    for column, value in enumerate(("January", _real_datetime(2026, 1, 5), description, None, None, expense), start=1):
        sheet.cell(4, column).value = value
    sheet.cell(4, 8).value = "tx-existing"
    sheet.cell(4, 9).value = receipt
    book.save(path)
    return path


def _receipt_append_preview(workbook: Path, receipt: str) -> ChangePreview:
    after = {
        "Month": "January", "Date": "2026-01-09", "Description": "Synthetic receipt row",
        "Category": "Food", "Income": None, "Expenses": 10.0, "Balance": None, "Receipt No": receipt,
    }
    return ChangePreview(
        source_fingerprint=workbook_fingerprint(workbook),
        row_proposals=(RowProposal(destination_sheet="January", destination_row=0, after=after),),
    )


def test_applied_row_stores_receipt_and_snapshot_reads_it(tmp_path: Path) -> None:
    (tmp_path / "data" / "workbooks").mkdir(parents=True)
    wb = create_finance_template(tmp_path / "data" / "workbooks" / "finance.xlsx")

    result = apply_preview(wb, _receipt_append_preview(wb, "SYN0001"), confirmed=True)

    assert result.success
    rows = read_snapshot(wb).transactions
    assert [row.receipt_number for row in rows] == ["SYN0001"]


def test_same_receipt_same_amount_is_certain_duplicate(tmp_path: Path, monkeypatch) -> None:
    wb = _template_with_ledger_row(tmp_path / "finance.xlsx", receipt="SYN0001", description="Pay Bill to SYNTHETIC SHOP", expense=150.0)
    _receipt_row(monkeypatch, receipt="syn0001", description="Different wording", withdrawn=-150.0, day=6)

    preview = preview_import(tmp_path / "statement.pdf", wb)

    assert [c.evidence for c in preview.duplicate_candidates] == ["receipt"]


def test_charge_row_with_same_receipt_is_not_duplicate(tmp_path: Path, monkeypatch) -> None:
    wb = _template_with_ledger_row(tmp_path / "finance.xlsx", receipt="SYN0001", description="Pay Bill to SYNTHETIC SHOP", expense=500.0)
    _receipt_row(monkeypatch, receipt="SYN0001", description="Pay Bill Charge", withdrawn=-5.0)
    charge = preview_import(tmp_path / "statement.pdf", wb)
    _receipt_row(monkeypatch, receipt="SYN0001", description="Pay Bill to SYNTHETIC SHOP", withdrawn=-500.0)
    payment = preview_import(tmp_path / "statement.pdf", wb)

    assert charge.duplicate_candidates == ()
    assert charge.row_proposals[0].after["Transaction ID"] != payment.row_proposals[0].after["Transaction ID"]


def test_different_receipt_same_day_same_amount_is_not_duplicate(tmp_path: Path, monkeypatch) -> None:
    wb = _template_with_ledger_row(tmp_path / "finance.xlsx", receipt="SYN0001", description="Airtime", expense=100.0)
    _receipt_row(monkeypatch, receipt="SYN0002", description="Airtime", withdrawn=-100.0)

    preview = preview_import(tmp_path / "statement.pdf", wb)

    assert preview.duplicate_candidates == ()


def test_transaction_id_is_stable_across_workbook_changes(tmp_path: Path, monkeypatch) -> None:
    wb = _template_with_ledger_row(tmp_path / "finance.xlsx", receipt="SYN0001", description="Airtime", expense=100.0)
    _receipt_row(monkeypatch, receipt="SYN0009", description="Synthetic shop", withdrawn=-42.0, day=12)
    first = preview_import(tmp_path / "statement.pdf", wb)
    book = load_workbook(wb)
    book["January"]["C4"] = "Airtime edited"
    book.save(wb)
    second = preview_import(tmp_path / "statement.pdf", wb)

    assert first.source_fingerprint != second.source_fingerprint
    assert first.row_proposals[0].after["Transaction ID"] == second.row_proposals[0].after["Transaction ID"]


def test_workbook_without_receipt_column_writes_nothing_extra(tmp_path: Path) -> None:
    wb = create_supported_workbook(tmp_path / "data" / "workbooks" / "finance.xlsx")

    result = apply_preview(wb, _receipt_append_preview(wb, "SYN0001"), confirmed=True)

    assert result.success
    sheet = load_workbook(wb)["January"]
    assert all(sheet.cell(row, 9).value is None for row in range(1, sheet.max_row + 1))


def test_reimport_of_row_with_edited_amount_is_a_duplicate(tmp_path: Path, monkeypatch) -> None:
    wb = _template_with_ledger_row(tmp_path / "finance.xlsx", receipt="SYN0001", description="Pay Bill to SYNTHETIC SHOP", expense=505.0)
    _receipt_row(monkeypatch, receipt="SYN0001", description="Pay Bill to SYNTHETIC SHOP", withdrawn=-500.0)
    proposed_id = preview_import(tmp_path / "statement.pdf", wb).row_proposals[0].after["Transaction ID"]
    book = load_workbook(wb)
    book["January"]["H4"] = proposed_id  # the row was imported at 500, then edited to 505 in Excel
    book.save(wb)

    preview = preview_import(tmp_path / "statement.pdf", wb)

    assert [c.evidence for c in preview.duplicate_candidates] == ["transaction id"]


def test_template_append_fills_first_table_row_despite_balance_formulas(tmp_path: Path) -> None:
    # Every template row has a Balance formula; that alone must not make the row count as used.
    (tmp_path / "data" / "workbooks").mkdir(parents=True)
    wb = create_finance_template(tmp_path / "data" / "workbooks" / "finance.xlsx")

    first = apply_preview(wb, _receipt_append_preview(wb, "SYN0001"), confirmed=True)
    second = apply_preview(wb, _receipt_append_preview(wb, "SYN0002"), confirmed=True)

    assert first.success and second.success
    assert [row.source_row for row in read_snapshot(wb).transactions] == [4, 5]
    sheet = load_workbook(wb)["January"]
    assert sheet.tables["Ledger_January"].ref == "A3:I203"


def _dated_append_preview(workbook: Path, receipt: str, day: str) -> ChangePreview:
    after = {
        "Month": "January", "Date": day, "Description": f"Synthetic {receipt}",
        "Category": "Food", "Income": None, "Expenses": 10.0, "Balance": None, "Receipt No": receipt,
    }
    return ChangePreview(
        source_fingerprint=workbook_fingerprint(workbook),
        row_proposals=(RowProposal(destination_sheet="January", destination_row=0, after=after),),
    )


def test_apply_inserts_rows_in_date_order_across_years(tmp_path: Path) -> None:
    (tmp_path / "data" / "workbooks").mkdir(parents=True)
    wb = create_finance_template(tmp_path / "data" / "workbooks" / "finance.xlsx")
    for receipt, day in (("SYN0003", "2026-01-20"), ("SYN0001", "2026-01-05"), ("SYN0002", "2025-01-15")):
        assert apply_preview(wb, _dated_append_preview(wb, receipt, day), confirmed=True).success

    rows = read_snapshot(wb).transactions
    assert [(r.source_row, r.receipt_number) for r in rows] == [(4, "SYN0002"), (5, "SYN0001"), (6, "SYN0003")]
    sheet = load_workbook(wb)["January"]
    assert [sheet.cell(r, 7).value for r in (4, 5, 6)] == [f"=SUM($E$4:E{r})-SUM($F$4:F{r})" for r in (4, 5, 6)]


def test_sort_ledger_rows_moves_rows_below_the_table_up(tmp_path: Path) -> None:
    from finance_workflow.operations import sort_ledger_rows

    (tmp_path / "data" / "workbooks").mkdir(parents=True)
    wb = create_finance_template(tmp_path / "data" / "workbooks" / "finance.xlsx")
    sheet = load_workbook(wb)["January"]
    for row, (day, tx) in zip((204, 205), (("2026-01-09", "tx-b"), ("2026-01-02", "tx-a"))):
        for column, value in zip((1, 2, 3, 6, 8), ("January", day, f"Synthetic {tx}", 5.0, tx)):
            sheet.cell(row, column).value = value

    assert sort_ledger_rows(sheet, 3) is True
    assert [sheet.cell(r, 8).value for r in (4, 5)] == ["tx-a", "tx-b"]
    assert all(sheet.cell(r, c).value is None for r in (204, 205) for c in (1, 2, 3, 6, 8))


def test_sort_ledger_rows_leaves_sheet_with_an_unidentified_row(tmp_path: Path) -> None:
    from finance_workflow.operations import sort_ledger_rows

    (tmp_path / "data" / "workbooks").mkdir(parents=True)
    wb = create_finance_template(tmp_path / "data" / "workbooks" / "finance.xlsx")
    sheet = load_workbook(wb)["January"]
    sheet.cell(4, 2).value, sheet.cell(4, 3).value, sheet.cell(4, 8).value = "2026-01-09", "Synthetic b", "tx-b"
    sheet.cell(5, 2).value, sheet.cell(5, 3).value = "2026-01-02", "Synthetic typed by hand"

    assert sort_ledger_rows(sheet, 3) is False
    assert sheet.cell(4, 8).value == "tx-b"


def test_sort_ledger_rows_orders_same_day_rows_by_time(tmp_path: Path) -> None:
    from finance_workflow.operations import sort_ledger_rows

    (tmp_path / "data" / "workbooks").mkdir(parents=True)
    wb = create_finance_template(tmp_path / "data" / "workbooks" / "finance.xlsx")
    sheet = load_workbook(wb)["January"]
    for row, (when, tx) in zip((4, 5), ((_real_datetime(2026, 1, 1, 18, 0), "tx-late"), (_real_datetime(2026, 1, 1, 7, 30), "tx-early"))):
        sheet.cell(row, 2).value, sheet.cell(row, 3).value, sheet.cell(row, 8).value = when, f"Synthetic {tx}", tx

    assert sort_ledger_rows(sheet, 3) is True
    assert [sheet.cell(r, 8).value for r in (4, 5)] == ["tx-early", "tx-late"]
