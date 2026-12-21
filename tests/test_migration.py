from pathlib import Path

from openpyxl import load_workbook
import pytest

from finance_workflow.migration import build_migration_candidate, preview_migration
from finance_workflow.models import MigrationDecision
from finance_workflow.taxonomy import Merchant, MerchantAlias, TaxonomyNode
from tests.fixtures.workbooks import create_migration_workbook


SYNTHETIC_TAXONOMY = (
    TaxonomyNode("purpose_root", "purpose", "Synthetic Root", None, True),
    TaxonomyNode("purpose_test", "purpose", "Synthetic Test", "purpose_root", True),
    TaxonomyNode("flow_expense", "flow", "Synthetic Expense", None, True),
    TaxonomyNode("tag_test", "tag", "Synthetic Tag", None, True),
)
SYNTHETIC_MERCHANTS = (Merchant("merchant_test", "Synthetic Merchant", True),)
SYNTHETIC_ALIASES = (
    MerchantAlias("alias_test", "merchant_test", "synthetic repeat shop", "exact", True),
)


def test_migration_preview_is_read_only(tmp_path: Path) -> None:
    source = create_migration_workbook(tmp_path / "legacy.xlsx")
    before = source.read_bytes()

    preview = preview_migration(source)

    assert source.read_bytes() == before
    assert preview.source_row_count == 4
    assert preview.expense_total == 140.0
    assert preview.groups


def test_migration_groups_conflicts_for_row_review(tmp_path: Path) -> None:
    source = create_migration_workbook(tmp_path / "legacy.xlsx")
    preview = preview_migration(source)

    conflict = next(group for group in preview.groups if "conflict" in group.normalized_key)
    repeat = next(group for group in preview.groups if "repeat" in group.normalized_key)
    assert conflict.needs_row_review
    assert conflict.legacy_label_counts == {"Food": 1, "Transport": 1}
    assert not repeat.needs_row_review


def test_migration_candidate_preserves_legacy_values_and_source(tmp_path: Path) -> None:
    source = create_migration_workbook(tmp_path / "legacy.xlsx")
    candidate = tmp_path / "candidate.xlsx"
    before = source.read_bytes()

    result = build_migration_candidate(
        source,
        candidate,
        taxonomy=SYNTHETIC_TAXONOMY,
        merchants=SYNTHETIC_MERCHANTS,
        aliases=SYNTHETIC_ALIASES,
        decisions=(MigrationDecision("tx-repeat-1", purpose_leaf_id="purpose_test", owner_approved=True),),
        confirmed=True,
    )

    assert source.read_bytes() == before
    assert result.candidate_path == str(candidate)
    assert candidate.exists()

    workbook = load_workbook(candidate, data_only=False)
    ledger = workbook["January"]
    assert ledger["H4"].value == "tx-repeat-1"
    assert "Legacy Category" in (workbook["January"].cell(3, column).value for column in range(1, ledger.max_column + 1))
    workbook.close()


def test_migration_keeps_nonapproved_decisions_pending(tmp_path: Path) -> None:
    source = create_migration_workbook(tmp_path / "legacy.xlsx")
    candidate = tmp_path / "candidate.xlsx"

    result = build_migration_candidate(
        source, candidate, taxonomy=SYNTHETIC_TAXONOMY,
        merchants=SYNTHETIC_MERCHANTS, aliases=SYNTHETIC_ALIASES,
        decisions=(MigrationDecision("tx-repeat-1", purpose_leaf_id="purpose_test", owner_approved=False),),
        confirmed=True,
    )

    assert candidate.exists()
    workbook = load_workbook(candidate, data_only=False)
    labels = workbook["Transaction Labels"]
    assert any(
        labels.cell(row, 1).value == "tx-repeat-1"
        and labels.cell(row, 5).value == "pending"
        for row in range(2, labels.max_row + 1)
    )
    workbook.close()


def test_migration_refuses_overwrite_or_same_path(tmp_path: Path) -> None:
    source = create_migration_workbook(tmp_path / "legacy.xlsx")

    same = build_migration_candidate(source, source, taxonomy=SYNTHETIC_TAXONOMY, merchants=SYNTHETIC_MERCHANTS, aliases=SYNTHETIC_ALIASES, decisions=(), confirmed=True)
    assert same.issues and same.issues[0].code == "same_source_and_candidate"

    candidate = tmp_path / "existing.xlsx"
    candidate.write_bytes(b"existing")
    existing = build_migration_candidate(source, candidate, taxonomy=SYNTHETIC_TAXONOMY, merchants=SYNTHETIC_MERCHANTS, aliases=SYNTHETIC_ALIASES, decisions=(), confirmed=True)
    assert existing.issues and existing.issues[0].code == "candidate_exists"
    assert candidate.read_bytes() == b"existing"


def test_migration_reconciles_counts_and_flow_totals(tmp_path: Path) -> None:
    source = create_migration_workbook(tmp_path / "legacy.xlsx")
    candidate = tmp_path / "candidate.xlsx"

    result = build_migration_candidate(
        source, candidate, taxonomy=SYNTHETIC_TAXONOMY,
        merchants=SYNTHETIC_MERCHANTS, aliases=SYNTHETIC_ALIASES,
        decisions=(), confirmed=True,
    )

    assert not result.issues
    assert result.source_row_count == result.candidate_row_count == 4
    assert result.income_total == 0.0
    assert result.expense_total == 140.0


def _legacy_workbook_without_transaction_ids(path: Path) -> Path:
    source = create_migration_workbook(path)
    workbook = load_workbook(source)
    sheet = workbook["January"]
    sheet.delete_cols(8)
    for table in sheet.tables.values():
        table.ref = "A3:G7"
    workbook.save(source)
    workbook.close()
    return source


def test_migration_assigns_deterministic_ids_when_source_has_no_id_column(tmp_path: Path) -> None:
    source = _legacy_workbook_without_transaction_ids(tmp_path / "legacy-no-ids.xlsx")
    candidate = tmp_path / "candidate.xlsx"
    original_bytes = source.read_bytes()

    first_preview = preview_migration(source)
    second_preview = preview_migration(source)
    first_ids = {transaction_id for group in first_preview.groups for transaction_id in group.transaction_ids}
    second_ids = {transaction_id for group in second_preview.groups for transaction_id in group.transaction_ids}

    result = build_migration_candidate(
        source,
        candidate,
        taxonomy=SYNTHETIC_TAXONOMY,
        merchants=SYNTHETIC_MERCHANTS,
        aliases=SYNTHETIC_ALIASES,
        decisions=(),
        confirmed=True,
    )

    assert len(first_ids) == 4
    assert first_ids == second_ids
    assert all(len(transaction_id) == 36 for transaction_id in first_ids)
    assert not result.issues
    assert source.read_bytes() == original_bytes
    workbook = load_workbook(candidate, data_only=False)
    sheet = workbook["January"]
    headers = {str(sheet.cell(3, column).value): column for column in range(1, sheet.max_column + 1)}
    id_column = headers["Transaction ID"]
    persisted_ids = {str(sheet.cell(row, id_column).value) for row in range(4, 8)}
    workbook.close()
    assert persisted_ids == first_ids


def test_migration_persists_owner_decisions_for_generated_ids(tmp_path: Path) -> None:
    source = _legacy_workbook_without_transaction_ids(tmp_path / "legacy-no-ids.xlsx")
    preview = preview_migration(source)
    generated_ids = {transaction_id for group in preview.groups for transaction_id in group.transaction_ids}
    approved_id, pending_id = sorted(generated_ids)[:2]
    candidate = tmp_path / "candidate.xlsx"

    result = build_migration_candidate(
        source,
        candidate,
        taxonomy=SYNTHETIC_TAXONOMY,
        merchants=SYNTHETIC_MERCHANTS,
        aliases=SYNTHETIC_ALIASES,
        decisions=(
            MigrationDecision(
                approved_id,
                flow_id="flow_expense",
                purpose_leaf_id="purpose_test",
                tag_ids=("tag_test",),
                merchant_id="merchant_test",
                merchant_alias_id="alias_test",
                owner_approved=True,
            ),
            MigrationDecision(pending_id, purpose_leaf_id="purpose_test", owner_approved=False),
        ),
        confirmed=True,
    )

    assert not result.issues
    workbook = load_workbook(candidate, data_only=False)
    labels = workbook["Transaction Labels"]
    rows = {
        (labels.cell(row, 1).value, labels.cell(row, 2).value): labels.cell(row, 5).value
        for row in range(2, labels.max_row + 1)
        if labels.cell(row, 1).value
    }
    workbook.close()
    assert rows[(approved_id, "purpose")] == "owner-approved"
    assert rows[(approved_id, "flow")] == "owner-approved"
    assert rows[(approved_id, "tag")] == "owner-approved"
    assert rows[(pending_id, "purpose")] == "pending"
    workbook = load_workbook(candidate, data_only=False)
    aliases = workbook["Merchant Aliases"]
    assert aliases["E2"].value is True
    workbook.close()


def test_migrated_candidate_has_appendable_classification_tables(tmp_path: Path) -> None:
    from finance_workflow.models import ChangePreview, RowProposal
    from finance_workflow.operations import apply_preview
    from finance_workflow.taxonomy import ClassificationAssignment, taxonomy_fingerprint
    from finance_workflow.workbook import read_snapshot

    source = _legacy_workbook_without_transaction_ids(tmp_path / "legacy-no-ids.xlsx")
    candidate = tmp_path / "candidate.xlsx"
    result = build_migration_candidate(
        source, candidate, taxonomy=SYNTHETIC_TAXONOMY, merchants=SYNTHETIC_MERCHANTS,
        aliases=SYNTHETIC_ALIASES, decisions=(), confirmed=True,
    )
    assert not result.issues

    snapshot = read_snapshot(candidate)
    preview = ChangePreview(
        source_fingerprint=snapshot.fingerprint_sha256,
        taxonomy_fingerprint=taxonomy_fingerprint(snapshot.taxonomy_nodes, snapshot.merchant_aliases),
        row_proposals=(RowProposal("January", 0, after={
            "Month": "January", "Date": "2026-01-20", "Description": "Synthetic appended purchase",
            "Category": None, "Expenses": 3.0, "Transaction ID": "tx-appended",
        }, classification=ClassificationAssignment(
            "tx-appended", "flow_expense", "purpose_test", (), None, "manual", 1.0,
            "Explicit synthetic approval", "owner-approved",
        )),),
    )

    applied = apply_preview(candidate, preview, confirmed=True)

    assert applied.success
    migrated = load_workbook(candidate, data_only=False)
    assert migrated["Transaction Labels"].tables["TransactionLabelsTable"].ref == "A1:E3"
    assert migrated["Merchant Aliases"].tables["MerchantAliasesTable"].ref == "A1:E2"
    migrated.close()


def test_invalid_or_unknown_migration_decision_blocks_candidate(tmp_path: Path) -> None:
    source = _legacy_workbook_without_transaction_ids(tmp_path / "legacy-no-ids.xlsx")
    generated_id = next(iter(preview_migration(source).groups[0].transaction_ids))
    candidate = tmp_path / "candidate.xlsx"

    result = build_migration_candidate(
        source,
        candidate,
        taxonomy=SYNTHETIC_TAXONOMY,
        merchants=SYNTHETIC_MERCHANTS,
        aliases=SYNTHETIC_ALIASES,
        decisions=(MigrationDecision(generated_id, purpose_leaf_id="unknown-purpose", owner_approved=True),),
        confirmed=True,
    )

    assert not candidate.exists()
    assert {issue.code for issue in result.issues} >= {"invalid_purpose"}


def test_unknown_transaction_decision_blocks_candidate(tmp_path: Path) -> None:
    source = create_migration_workbook(tmp_path / "legacy.xlsx")
    candidate = tmp_path / "candidate.xlsx"

    result = build_migration_candidate(
        source,
        candidate,
        taxonomy=SYNTHETIC_TAXONOMY,
        merchants=SYNTHETIC_MERCHANTS,
        aliases=SYNTHETIC_ALIASES,
        decisions=(MigrationDecision(
            "unknown-transaction", purpose_leaf_id="purpose_test", owner_approved=True,
        ),),
        confirmed=True,
    )

    assert "unknown_transaction_id" in {issue.code for issue in result.issues}
    assert not candidate.exists()


def test_transaction_merchant_decision_requires_a_persistable_alias(tmp_path: Path) -> None:
    source = create_migration_workbook(tmp_path / "legacy.xlsx")
    candidate = tmp_path / "candidate.xlsx"

    result = build_migration_candidate(
        source,
        candidate,
        taxonomy=SYNTHETIC_TAXONOMY,
        merchants=SYNTHETIC_MERCHANTS,
        aliases=SYNTHETIC_ALIASES,
        decisions=(MigrationDecision(
            "tx-repeat-1", purpose_leaf_id="purpose_test", merchant_id="merchant_test", owner_approved=True,
        ),),
        confirmed=True,
    )

    assert "merchant_alias_required" in {issue.code for issue in result.issues}
    assert not candidate.exists()


def test_duplicate_preexisting_transaction_ids_block_migration(tmp_path: Path) -> None:
    source = create_migration_workbook(tmp_path / "legacy-duplicate-ids.xlsx")
    workbook = load_workbook(source)
    sheet = workbook["January"]
    sheet["H5"] = sheet["H4"].value
    workbook.save(source)
    workbook.close()

    preview = preview_migration(source)
    candidate = tmp_path / "candidate.xlsx"
    result = build_migration_candidate(
        source,
        candidate,
        taxonomy=SYNTHETIC_TAXONOMY,
        merchants=SYNTHETIC_MERCHANTS,
        aliases=SYNTHETIC_ALIASES,
        decisions=(),
        confirmed=True,
    )

    assert "duplicate_transaction_id" in {issue.code for issue in preview.issues}
    assert "duplicate_transaction_id" in {issue.code for issue in result.issues}
    assert not candidate.exists()


@pytest.mark.parametrize("malformed_id", ["bad id value", " tx-repeat-1 ", 123])
def test_malformed_preexisting_transaction_ids_block_migration(tmp_path: Path, malformed_id: object) -> None:
    source = create_migration_workbook(tmp_path / "legacy-malformed-ids.xlsx")
    workbook = load_workbook(source)
    workbook["January"]["H4"] = malformed_id
    workbook.save(source)
    workbook.close()

    candidate = tmp_path / "candidate.xlsx"
    result = build_migration_candidate(
        source,
        candidate,
        taxonomy=SYNTHETIC_TAXONOMY,
        merchants=SYNTHETIC_MERCHANTS,
        aliases=SYNTHETIC_ALIASES,
        decisions=(),
        confirmed=True,
    )

    assert "malformed_transaction_id" in {issue.code for issue in result.issues}
    assert not candidate.exists()


from openpyxl import Workbook

from finance_workflow.workbook import read_snapshot as _read_snapshot


def _legacy_layout(path: Path, *, headers, rows, sheet_title: str = "January", extra=None) -> Path:
    workbook = Workbook()
    categories = workbook.active
    categories.title = "Categories"
    categories.sheet_state = "hidden"
    for index, name in enumerate(("Food", "Transport", "Income"), start=1):
        categories.cell(index, 1, name)
    sheet = workbook.create_sheet(sheet_title)
    sheet.append(list(headers))
    for row in rows:
        sheet.append(list(row))
    if extra:
        extra(workbook)
    workbook.save(path)
    return path


def test_notes_in_column_i_survive_migration(tmp_path: Path) -> None:
    source = _legacy_layout(
        tmp_path / "legacy.xlsx",
        headers=["Month", "Date", "Description", "Category", "Income", "Expenses", "Balance", None, "Notes"],
        rows=[
            ["January", "2026-01-05", "Synthetic Shop", "Food", None, 20.0, None, None, "note-one"],
            ["January", "2026-01-06", "Synthetic Cafe", None, None, 30.0, None, None, "note-two"],
        ],
    )
    candidate = tmp_path / "candidate.xlsx"

    result = build_migration_candidate(
        source, candidate, taxonomy=SYNTHETIC_TAXONOMY, merchants=SYNTHETIC_MERCHANTS,
        aliases=(), decisions=(), confirmed=True,
    )

    assert not result.issues
    sheet = load_workbook(candidate)["January"]
    assert sheet["I1"].value == "Notes"
    assert [sheet["I2"].value, sheet["I3"].value] == ["note-one", "note-two"]


def test_sheet_name_with_space_builds(tmp_path: Path) -> None:
    source = _legacy_layout(
        tmp_path / "legacy.xlsx",
        headers=["Month", "Date", "Description", "Category", "Income", "Expenses", "Balance"],
        rows=[["2025 January", "2025-01-05", "Synthetic Shop", "Food", None, 20.0, None]],
        sheet_title="2025 January",
    )

    result = build_migration_candidate(
        source, tmp_path / "candidate.xlsx", taxonomy=SYNTHETIC_TAXONOMY, merchants=SYNTHETIC_MERCHANTS,
        aliases=(), decisions=(), confirmed=True,
    )

    assert not result.issues


def test_alias_active_state_is_kept_without_decisions(tmp_path: Path) -> None:
    source = create_migration_workbook(tmp_path / "legacy.xlsx")
    candidate = tmp_path / "candidate.xlsx"

    result = build_migration_candidate(
        source, candidate, taxonomy=SYNTHETIC_TAXONOMY, merchants=SYNTHETIC_MERCHANTS,
        aliases=SYNTHETIC_ALIASES, decisions=(), confirmed=True,
    )

    assert not result.issues
    assert [alias.active for alias in _read_snapshot(candidate).merchant_aliases] == [True]


def test_source_labels_are_kept_without_decisions(tmp_path: Path) -> None:
    from tests.fixtures.workbooks import create_period_alias_workbook

    source = create_period_alias_workbook(tmp_path / "legacy.xlsx")
    candidate = tmp_path / "candidate.xlsx"

    result = build_migration_candidate(
        source, candidate, taxonomy=SYNTHETIC_TAXONOMY, merchants=SYNTHETIC_MERCHANTS,
        aliases=(), decisions=(), confirmed=True,
    )

    assert not result.issues
    labels = [
        (label.transaction_id, label.dimension, label.label_id, label.review_status)
        for label in _read_snapshot(candidate).transaction_labels
    ]
    assert labels == [("tx-2026-01", "purpose", "purpose_test", "owner-approved")]


def test_numeric_category_round_trips(tmp_path: Path) -> None:
    source = _legacy_layout(
        tmp_path / "legacy.xlsx",
        headers=["Month", "Date", "Description", "Category", "Income", "Expenses", "Balance", "Transaction ID"],
        rows=[["January", "2026-01-05", "Synthetic Shop", 5, None, 20.0, None, "tx-num-1"]],
    )
    candidate = tmp_path / "candidate.xlsx"

    build_migration_candidate(
        source, candidate, taxonomy=SYNTHETIC_TAXONOMY, merchants=SYNTHETIC_MERCHANTS,
        aliases=(), decisions=(), confirmed=True,
    )

    codes = {issue.code for issue in _read_snapshot(candidate).issues}
    assert "category_not_in_validation" not in codes


def test_replaced_registry_has_no_gaps(tmp_path: Path) -> None:
    def add_merchants(workbook) -> None:
        sheet = workbook.create_sheet("Merchants")
        sheet.append(["Merchant ID", "Display Name", "Active"])
        sheet.append(["merchant_old_a", "Old A", True])
        sheet.append(["merchant_old_b", "Old B", True])

    source = create_migration_workbook(tmp_path / "legacy.xlsx")
    workbook = load_workbook(source)
    add_merchants(workbook)
    workbook.save(source)
    workbook.close()
    candidate = tmp_path / "candidate.xlsx"

    result = build_migration_candidate(
        source, candidate, taxonomy=SYNTHETIC_TAXONOMY, merchants=SYNTHETIC_MERCHANTS,
        aliases=(), decisions=(), confirmed=True,
    )

    assert not result.issues
    sheet = load_workbook(candidate)["Merchants"]
    assert sheet.max_row == 2
    assert sheet["A2"].value == "merchant_test"


def test_confirmed_must_be_true(tmp_path: Path) -> None:
    source = create_migration_workbook(tmp_path / "legacy.xlsx")
    candidate = tmp_path / "candidate.xlsx"

    result = build_migration_candidate(
        source, candidate, taxonomy=SYNTHETIC_TAXONOMY, merchants=SYNTHETIC_MERCHANTS,
        aliases=SYNTHETIC_ALIASES, decisions=(), confirmed="no",
    )

    assert [issue.code for issue in result.issues] == ["confirmation_required"]
    assert not candidate.exists()


def test_missing_source_returns_issue(tmp_path: Path) -> None:
    result = build_migration_candidate(
        tmp_path / "missing.xlsx", tmp_path / "candidate.xlsx", taxonomy=SYNTHETIC_TAXONOMY,
        merchants=SYNTHETIC_MERCHANTS, aliases=(), decisions=(), confirmed=True,
    )

    assert [issue.code for issue in result.issues] == ["missing_path"]


def test_missing_candidate_folder_returns_issue(tmp_path: Path) -> None:
    source = create_migration_workbook(tmp_path / "legacy.xlsx")

    result = build_migration_candidate(
        source, tmp_path / "no-such-folder" / "candidate.xlsx", taxonomy=SYNTHETIC_TAXONOMY,
        merchants=SYNTHETIC_MERCHANTS, aliases=(), decisions=(), confirmed=True,
    )

    assert [issue.code for issue in result.issues] == ["missing_path"]


def test_deep_json_is_value_error(tmp_path: Path) -> None:
    from finance_workflow.migration import load_migration_taxonomy_json

    deep = tmp_path / "deep.json"
    deep.write_text("[" * 200_000 + "]" * 200_000, encoding="utf-8")

    with pytest.raises(ValueError):
        load_migration_taxonomy_json(deep)


def test_existing_candidate_is_never_overwritten(tmp_path: Path, monkeypatch) -> None:
    from finance_workflow import migration

    source = create_migration_workbook(tmp_path / "legacy.xlsx")
    candidate = tmp_path / "candidate.xlsx"
    real_read_snapshot = migration.read_snapshot

    def racing_read_snapshot(path):
        # Another writer creates the candidate after the early exists() check.
        if str(path).endswith(".tmp.xlsx") and not candidate.exists():
            candidate.write_bytes(b"owner file")
        return real_read_snapshot(path)

    monkeypatch.setattr(migration, "read_snapshot", racing_read_snapshot)

    result = build_migration_candidate(
        source, candidate, taxonomy=SYNTHETIC_TAXONOMY, merchants=SYNTHETIC_MERCHANTS,
        aliases=(), decisions=(), confirmed=True,
    )

    assert "candidate_exists" in {issue.code for issue in result.issues}
    assert candidate.read_bytes() == b"owner file"
    assert not list(tmp_path.glob(".candidate-*.tmp.xlsx"))


def test_non_latin_descriptions_get_distinct_keys() -> None:
    from finance_workflow.migration import _normalize_key

    assert _normalize_key("مطعم") != _normalize_key("متجر")


def test_category_dropdown_shows_error_message(tmp_path: Path) -> None:
    source = create_migration_workbook(tmp_path / "legacy.xlsx")
    candidate = tmp_path / "candidate.xlsx"
    build_migration_candidate(
        source, candidate, taxonomy=SYNTHETIC_TAXONOMY, merchants=SYNTHETIC_MERCHANTS,
        aliases=(), decisions=(), confirmed=True,
    )

    validations = load_workbook(candidate)["January"].data_validations.dataValidation
    assert validations
    assert all(validation.showErrorMessage for validation in validations)
