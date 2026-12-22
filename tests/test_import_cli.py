from pathlib import Path

import pytest

import mpesa_import
from finance_workflow.models import ChangePreview, ValidationIssue


def _preview_fixture() -> ChangePreview:
    return ChangePreview(source_fingerprint="fixture")


def _preview_fixture_missing() -> ChangePreview:
    return ChangePreview(
        source_fingerprint="",
        issues=(ValidationIssue(code="missing_workbook", message="Workbook not found"),),
    )


def _password_required_preview() -> ChangePreview:
    return ChangePreview(
        source_fingerprint="fixture",
        issues=(ValidationIssue(code="password_required", message="The PDF is password-protected"),),
    )


def _inputs(tmp_path: Path) -> tuple[Path, Path]:
    statement = tmp_path / "statement.pdf"
    workbook = tmp_path / "ledger.xlsx"
    statement.write_bytes(b"pdf")
    workbook.touch()
    return statement, workbook


def test_default_invocation_is_preview_only(tmp_path: Path, monkeypatch) -> None:
    statement, workbook = _inputs(tmp_path)
    calls = []
    monkeypatch.setattr(mpesa_import, "preview_import",
                        lambda source, target: calls.append((source, target)) or _preview_fixture())

    exit_code = mpesa_import.run_cli(["--statement", str(statement), "--workbook", str(workbook)], interactive=False)

    assert exit_code == 0
    assert calls == [(statement, workbook)]


def test_apply_flag_is_gone(tmp_path: Path) -> None:
    statement, workbook = _inputs(tmp_path)

    with pytest.raises(SystemExit):
        mpesa_import.run_cli(
            ["--statement", str(statement), "--workbook", str(workbook), "--apply"], interactive=True,
        )


def test_password_argument_is_not_accepted(tmp_path: Path) -> None:
    statement, workbook = _inputs(tmp_path)

    with pytest.raises(SystemExit):
        mpesa_import.run_cli(
            ["--statement", str(statement), "--workbook", str(workbook), "--password", "secret"], interactive=False,
        )


def test_encrypted_pdf_prompts_once_when_interactive(tmp_path: Path, monkeypatch) -> None:
    statement, workbook = _inputs(tmp_path)
    calls = []

    def fake_preview(source, target, password_provider=None):
        if password_provider is None:
            calls.append(None)
            return _password_required_preview()
        calls.append(password_provider())
        return _preview_fixture()

    prompts = []

    def prompt(message: str) -> str:
        prompts.append(message)
        return "pw"

    monkeypatch.setattr(mpesa_import, "preview_import", fake_preview)

    exit_code = mpesa_import.run_cli(
        ["--statement", str(statement), "--workbook", str(workbook)], interactive=True, password_prompt=prompt,
    )

    assert exit_code == 0
    assert calls == [None, "pw"]
    assert prompts == ["PDF password: "]


def test_encrypted_pdf_non_interactive_does_not_prompt(tmp_path: Path, monkeypatch, capsys) -> None:
    statement, workbook = _inputs(tmp_path)
    monkeypatch.setattr(mpesa_import, "preview_import",
                        lambda source, target, password_provider=None: _password_required_preview())

    def must_not_prompt(message: str) -> str:
        raise AssertionError("prompted in a non-interactive run")

    exit_code = mpesa_import.run_cli(
        ["--statement", str(statement), "--workbook", str(workbook)], interactive=False,
        password_prompt=must_not_prompt,
    )

    assert exit_code == 0
    assert "password_required" in capsys.readouterr().out


def test_legacy_writer_is_gone() -> None:
    assert not hasattr(mpesa_import, "append_transactions")
    assert not hasattr(mpesa_import, "preview_fixture")


def test_missing_workbook_is_not_created(tmp_path: Path, monkeypatch) -> None:
    statement = tmp_path / "statement.pdf"
    workbook = tmp_path / "missing.xlsx"
    statement.write_bytes(b"pdf")
    monkeypatch.setattr(mpesa_import, "preview_import", lambda *args: _preview_fixture_missing())

    exit_code = mpesa_import.run_cli(["--statement", str(statement), "--workbook", str(workbook)])

    assert exit_code == 2
    assert not workbook.exists()


def test_cli_passes_only_explicit_statement_path(tmp_path: Path, monkeypatch) -> None:
    statement = tmp_path / "chosen.pdf"
    workbook = tmp_path / "ledger.xlsx"
    statement.write_bytes(b"pdf")
    workbook.touch()
    received = []
    monkeypatch.setattr(mpesa_import, "preview_import",
                        lambda source, target: received.append((source, target)) or _preview_fixture())

    exit_code = mpesa_import.run_cli(["--statement", str(statement), "--workbook", str(workbook)])

    assert exit_code == 0
    assert received == [(statement, workbook)]
