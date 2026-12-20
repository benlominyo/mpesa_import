from pathlib import Path

from openpyxl import load_workbook

from finance_workflow.migration import build_migration_candidate, preview_migration
from finance_workflow.models import MigrationDecision
from finance_workflow.taxonomy import Merchant, MerchantAlias, TaxonomyNode
from tests.fixtures.workbooks import create_migration_workbook


SYNTHETIC_TAXONOMY = (
    TaxonomyNode("purpose_root", "purpose", "Synthetic Root", None, True),
    TaxonomyNode("purpose_test", "purpose", "Synthetic Test", "purpose_root", True),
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


def test_migration_requires_explicit_decisions_for_approval(tmp_path: Path) -> None:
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
    assert not any(labels.cell(row, 1).value == "tx-repeat-1" for row in range(2, labels.max_row + 1))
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
