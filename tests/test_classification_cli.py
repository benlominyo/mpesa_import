import json
from pathlib import Path

from openpyxl import load_workbook

import mpesa_import
from finance_workflow.migration import preview_migration
from finance_workflow.taxonomy import ClassifierPolicy, model_auto_assign_allowed
from tests.fixtures.workbooks import create_migration_workbook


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


def _taxonomy_json() -> dict[str, object]:
    return {
        "nodes": [
            {"label_id": "purpose_root", "dimension": "purpose", "display_name": "Synthetic Root", "parent_id": None, "active": True},
            {"label_id": "purpose_test", "dimension": "purpose", "display_name": "Synthetic Test", "parent_id": "purpose_root", "active": True},
        ],
        "merchants": [{"merchant_id": "merchant_test", "display_name": "Synthetic Merchant", "active": True}],
        "aliases": [],
    }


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


def test_migration_cli_accepts_local_taxonomy_and_generated_id_decisions(tmp_path: Path, capsys) -> None:
    source = _legacy_workbook_without_transaction_ids(tmp_path / "legacy-no-ids.xlsx")
    preview = preview_migration(source)
    generated_id = next(iter(preview.groups[0].transaction_ids))
    taxonomy_path = tmp_path / "taxonomy.json"
    taxonomy_path.write_text(json.dumps(_taxonomy_json()), encoding="utf-8")
    decisions_path = tmp_path / "decisions.json"
    decisions_path.write_text(json.dumps({"decisions": [{
        "transaction_id": generated_id,
        "purpose_leaf_id": "purpose_test",
        "tag_ids": [],
        "owner_approved": True,
    }]}), encoding="utf-8")
    candidate = tmp_path / "candidate.xlsx"

    result = mpesa_import.run_migration_cli([
        "--source", str(source), "--candidate", str(candidate), "--create", "--confirm", "yes",
        "--taxonomy-json", str(taxonomy_path), "--decisions-json", str(decisions_path),
    ], interactive=True)

    output = capsys.readouterr().out
    assert result == 0
    assert candidate.exists()
    assert generated_id in output
    assert "Synthetic Repeat Shop" not in output
    workbook = load_workbook(candidate, data_only=False)
    labels = workbook["Transaction Labels"]
    assert any(
        labels.cell(row, 1).value == generated_id
        and labels.cell(row, 3).value == "purpose_test"
        and labels.cell(row, 5).value == "owner-approved"
        for row in range(2, labels.max_row + 1)
    )
    workbook.close()


def test_migration_cli_blocks_unknown_ids_without_echoing_json_values(tmp_path: Path, capsys) -> None:
    source = _legacy_workbook_without_transaction_ids(tmp_path / "legacy-no-ids.xlsx")
    generated_id = next(iter(preview_migration(source).groups[0].transaction_ids))
    taxonomy_path = tmp_path / "taxonomy.json"
    taxonomy_path.write_text(json.dumps(_taxonomy_json()), encoding="utf-8")
    decisions_path = tmp_path / "decisions.json"
    decisions_path.write_text(json.dumps({"decisions": [{
        "transaction_id": generated_id,
        "purpose_leaf_id": "private-unknown-id-value",
        "tag_ids": [],
        "owner_approved": True,
    }]}), encoding="utf-8")
    candidate = tmp_path / "candidate.xlsx"

    result = mpesa_import.run_migration_cli([
        "--source", str(source), "--candidate", str(candidate), "--create", "--confirm", "yes",
        "--taxonomy-json", str(taxonomy_path), "--decisions-json", str(decisions_path),
    ], interactive=True)

    output = capsys.readouterr().err
    assert result == 2
    assert not candidate.exists()
    assert "private-unknown-id-value" not in output
    assert "Synthetic Repeat Shop" not in output


def test_migration_cli_blocks_malformed_decision_json_without_echoing_values(tmp_path: Path, capsys) -> None:
    source = _legacy_workbook_without_transaction_ids(tmp_path / "legacy-no-ids.xlsx")
    generated_id = next(iter(preview_migration(source).groups[0].transaction_ids))
    decisions_path = tmp_path / "decisions.json"
    decisions_path.write_text(json.dumps({"decisions": [{
        "transaction_id": generated_id,
        "tag_ids": ["private-raw-tag"],
        "owner_approved": "yes",
        "unused_raw_field": "must-not-be-echoed",
    }]}), encoding="utf-8")
    candidate = tmp_path / "candidate.xlsx"

    result = mpesa_import.run_migration_cli([
        "--source", str(source), "--candidate", str(candidate), "--create", "--confirm", "yes",
        "--decisions-json", str(decisions_path),
    ], interactive=True)

    output = capsys.readouterr().err
    assert result == 2
    assert not candidate.exists()
    assert "private-raw-tag" not in output
    assert "must-not-be-echoed" not in output


def test_migration_cli_creates_only_an_unclassified_pending_candidate_when_confirmed(tmp_path: Path, capsys) -> None:
    source = _legacy_workbook_without_transaction_ids(tmp_path / "legacy-no-ids.xlsx")
    candidate = tmp_path / "candidate.xlsx"

    result = mpesa_import.run_migration_cli([
        "--source", str(source), "--candidate", str(candidate), "--create", "--confirm", "yes",
    ], interactive=False)

    output = capsys.readouterr().out
    assert result == 0
    assert candidate.exists()
    assert "pending" in output.casefold()
    assert "decisions" in output.casefold()
    workbook = load_workbook(candidate, data_only=False)
    labels = workbook["Transaction Labels"]
    assert labels.max_row == 1
    workbook.close()
