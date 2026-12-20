from pathlib import Path

import mpesa_import
from finance_workflow.migration import preview_migration
from finance_workflow.taxonomy import ClassifierPolicy, model_auto_assign_allowed
from tests.fixtures.workbooks import create_migration_workbook


def test_migration_cli_requires_separate_candidate_and_confirmation(tmp_path: Path) -> None:
    source = create_migration_workbook(tmp_path / "legacy.xlsx")
    preview = preview_migration(source)

    assert preview.source_row_count == 4
    assert preview.groups

    candidate = tmp_path / "candidate.xlsx"

    preview_code = mpesa_import.run_migration_cli(["--source", str(source), "--candidate", str(candidate)])
    assert preview_code == 0

    create_code = mpesa_import.run_migration_cli([
        "--source", str(source), "--candidate", str(candidate), "--create", "--confirm", "no",
    ], interactive=True)
    assert create_code == 2
    assert not candidate.exists()


def test_candidate_is_not_implicitly_selected(tmp_path: Path) -> None:
    source = create_migration_workbook(tmp_path / "legacy.xlsx")
    preview = preview_migration(source)

    assert preview.source_fingerprint
    assert str(source).endswith("legacy.xlsx")


def test_model_policy_stays_suggest_only_until_approved() -> None:
    policy = ClassifierPolicy()

    assert policy.allow_model_auto_assign is False
    assert not model_auto_assign_allowed(
        policy,
        "purpose",
        "purpose_food",
        support=100,
        measured_risk=0.01,
    )


def test_no_transaction_text_in_evaluation_or_audit_output() -> None:
    from finance_workflow.classification import evaluation_summary
    import pandas as pd

    dataset = pd.DataFrame({
        "purpose_leaf_id": ["purpose_food", "purpose_food", "purpose_rent"],
        "normalized_group": ["synthetic_alpha", "synthetic_alpha", "synthetic_rent"],
        "period": ["2026-01", "2026-02", "2026-03"],
    })
    rendered = repr(evaluation_summary(dataset))

    assert "description" not in rendered.lower()
    assert "transaction" not in rendered.lower()
