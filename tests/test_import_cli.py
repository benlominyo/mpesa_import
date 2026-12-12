from pathlib import Path

import mpesa_import


def test_default_invocation_is_preview_only(tmp_path: Path, monkeypatch) -> None:
    statement = tmp_path / "statement.pdf"
    workbook = tmp_path / "ledger.xlsx"
    statement.write_bytes(b"pdf")
    workbook.touch()

    calls = []
    monkeypatch.setattr(mpesa_import, "preview_import", lambda source, target: calls.append((source, target)) or mpesa_import.preview_fixture())
    monkeypatch.setattr(mpesa_import, "apply_preview", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("apply invoked")))

    exit_code = mpesa_import.run_cli(["--statement", str(statement), "--workbook", str(workbook)], interactive=False)

    assert exit_code == 0
    assert calls == [(statement, workbook)]


def test_apply_requires_interactive_confirmation(tmp_path: Path, monkeypatch) -> None:
    statement = tmp_path / "statement.pdf"
    workbook = tmp_path / "ledger.xlsx"
    statement.write_bytes(b"pdf")
    workbook.touch()

    monkeypatch.setattr(mpesa_import, "preview_import", lambda *args: mpesa_import.preview_fixture())
    monkeypatch.setattr(mpesa_import, "apply_preview", lambda *args, **kwargs: mpesa_import.apply_fixture(success=True))

    exit_code = mpesa_import.run_cli(["--statement", str(statement), "--workbook", str(workbook), "--apply"], interactive=True, confirm=lambda: False)

    assert exit_code == 2


def test_noninteractive_apply_refuses_write(tmp_path: Path, monkeypatch) -> None:
    statement = tmp_path / "statement.pdf"
    workbook = tmp_path / "ledger.xlsx"
    statement.write_bytes(b"pdf")
    workbook.touch()

    monkeypatch.setattr(mpesa_import, "preview_import", lambda *args: mpesa_import.preview_fixture())
    monkeypatch.setattr(mpesa_import, "apply_preview", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("noninteractive apply invoked")))

    exit_code = mpesa_import.run_cli(["--statement", str(statement), "--workbook", str(workbook), "--apply"], interactive=False)

    assert exit_code == 2


def test_missing_workbook_is_not_created(tmp_path: Path, monkeypatch) -> None:
    statement = tmp_path / "statement.pdf"
    workbook = tmp_path / "missing.xlsx"
    statement.write_bytes(b"pdf")

    monkeypatch.setattr(mpesa_import, "preview_import", lambda *args: mpesa_import.preview_fixture_missing())

    exit_code = mpesa_import.run_cli(["--statement", str(statement), "--workbook", str(workbook)])

    assert exit_code == 2
    assert not workbook.exists()


def test_cli_passes_only_explicit_statement_path(tmp_path: Path, monkeypatch) -> None:
    statement = tmp_path / "chosen.pdf"
    workbook = tmp_path / "ledger.xlsx"
    statement.write_bytes(b"pdf")
    workbook.touch()

    received = []
    monkeypatch.setattr(mpesa_import, "preview_import", lambda source, target: received.append((source, target)) or mpesa_import.preview_fixture())

    exit_code = mpesa_import.run_cli(["--statement", str(statement), "--workbook", str(workbook)])

    assert exit_code == 0
    assert received == [(statement, workbook)]
