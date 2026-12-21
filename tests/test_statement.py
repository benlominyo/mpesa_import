from pathlib import Path

import finance_workflow.statement as statement_module
from finance_workflow.statement import parse_statement
from tests.fixtures.statements import write_synthetic_pdf


class FakePage:
    def __init__(self, tables):
        self.tables = tables

    def extract_tables(self, *args, **kwargs):
        return self.tables


class FakePDF:
    def __init__(self, tables):
        self.pages = [FakePage(tables)]

    def close(self):
        pass


def _header():
    return [
        ["Receipt No.", "Completion Time", "Details", "Transaction Status", "Paid In", "Withdrawn", "Balance"],
    ]


def test_parses_transaction_and_preserves_receipt_number(tmp_path: Path, monkeypatch) -> None:
    pdf = write_synthetic_pdf(tmp_path / "statement.pdf")
    table = _header() + [["ABC123", "2026-01-05 10:30:00", "Synthetic Shop", "Completed", "", "125.50", "874.50"]]
    monkeypatch.setattr(statement_module.pdfplumber, "open", lambda *args, **kwargs: FakePDF([table]))

    result = parse_statement(pdf)

    assert not result.issues
    assert len(result.accepted_transactions) == 1
    transaction = result.accepted_transactions[0]
    assert transaction.receipt_number == "ABC123"
    assert transaction.description == "Synthetic Shop"
    assert transaction.withdrawn == 125.50


def test_excludes_noncompleted_status_with_count(tmp_path: Path, monkeypatch) -> None:
    pdf = write_synthetic_pdf(tmp_path / "statement.pdf")
    table = _header() + [["ABC124", "2026-01-06 10:30:00", "Pending Shop", "Pending", "", "10.00", "864.50"]]
    monkeypatch.setattr(statement_module.pdfplumber, "open", lambda *args, **kwargs: FakePDF([table]))

    result = parse_statement(pdf)

    assert result.accepted_transactions == ()
    assert result.excluded_status_counts == {"Pending": 1}


def test_reports_missing_required_fields_without_silent_drop(tmp_path: Path, monkeypatch) -> None:
    pdf = write_synthetic_pdf(tmp_path / "statement.pdf")
    table = _header() + [["", "not-a-date", "", "Completed", "", "", ""]]
    monkeypatch.setattr(statement_module.pdfplumber, "open", lambda *args, **kwargs: FakePDF([table]))

    result = parse_statement(pdf)

    assert result.accepted_transactions == ()
    assert result.issues
    assert any(issue.code == "malformed_transaction" for issue in result.issues)


def test_rejects_directory_and_unsupported_file(tmp_path: Path) -> None:
    directory_result = parse_statement(tmp_path)
    unsupported = tmp_path / "statement.csv"
    unsupported.write_text("synthetic")
    unsupported_result = parse_statement(unsupported)

    assert any(issue.code == "path_not_file" for issue in directory_result.issues)
    assert any(issue.code == "unsupported_file" for issue in unsupported_result.issues)


def test_password_and_malformed_statement_fail_closed(tmp_path: Path, monkeypatch) -> None:
    password_pdf = write_synthetic_pdf(tmp_path / "encrypted.pdf")
    from pdfminer.pdfdocument import PDFPasswordIncorrect

    def encrypted_open(*args, **kwargs):
        raise PDFPasswordIncorrect()

    monkeypatch.setattr(statement_module.pdfplumber, "open", encrypted_open)
    password_result = parse_statement(password_pdf, password_provider=lambda: "secret")
    assert password_result.issues
    assert any(issue.code == "incorrect_password" for issue in password_result.issues)

    malformed_pdf = write_synthetic_pdf(tmp_path / "malformed.pdf")
    monkeypatch.setattr(statement_module.pdfplumber, "open", lambda *args, **kwargs: FakePDF([[["not", "a", "statement"]]]))
    malformed_result = parse_statement(malformed_pdf)
    assert malformed_result.accepted_transactions == ()
    assert malformed_result.issues
    assert any(issue.code in {"statement_header_missing", "malformed_pdf"} for issue in malformed_result.issues)


from tests.fixtures.statements import write_ruled_statement_pdf


class FakeMultiPagePDF:
    def __init__(self, page_tables):
        self.pages = [FakePage(tables) for tables in page_tables]

    def close(self):
        pass


STATEMENT_HEADER = ["Receipt No.", "Completion Time", "Details", "Transaction Status", "Paid In", "Withdrawn", "Balance"]


def test_failed_row_without_amounts_is_excluded_not_blocking(tmp_path: Path, monkeypatch) -> None:
    pdf = write_synthetic_pdf(tmp_path / "statement.pdf")
    table = [STATEMENT_HEADER,
             ["S1", "2026-01-05 10:30:00", "Shop", "Completed", "", "125.50", "874.50"],
             ["S2", "2026-01-06 11:00:00", "Failed Shop", "Failed", "", "", ""]]
    monkeypatch.setattr(statement_module.pdfplumber, "open", lambda *args, **kwargs: FakePDF([table]))

    result = parse_statement(pdf)

    assert [t.receipt_number for t in result.accepted_transactions] == ["S1"]
    assert result.excluded_status_counts == {"Failed": 1}
    assert not [issue for issue in result.issues if issue.severity == "error"]


def test_continuation_page_without_header_reuses_last_header(tmp_path: Path) -> None:
    pdf = write_ruled_statement_pdf(tmp_path / "statement.pdf", [
        [STATEMENT_HEADER, ["S1", "2026-01-05 10:30:00", "Shop", "Completed", "", "125.50", "874.50"]],
        [["S3", "2026-01-07 09:00:00", "Page Two Shop", "Completed", "", "40.00", "834.50"]],
    ])

    result = parse_statement(pdf)

    assert [t.receipt_number for t in result.accepted_transactions] == ["S1", "S3"]


def test_unrecognized_table_is_warning_not_error(tmp_path: Path, monkeypatch) -> None:
    pdf = write_synthetic_pdf(tmp_path / "statement.pdf")
    summary = [["Statement summary", "Total"], ["Opening balance", "1000.00"]]
    body = [STATEMENT_HEADER, ["S1", "2026-01-05 10:30:00", "Shop", "Completed", "", "125.50", "874.50"]]
    monkeypatch.setattr(statement_module.pdfplumber, "open",
                        lambda *args, **kwargs: FakeMultiPagePDF([[summary], [body]]))

    result = parse_statement(pdf)

    severities = {issue.code: issue.severity for issue in result.issues}
    assert severities.get("unrecognized_table") == "warning"
    assert len(result.accepted_transactions) == 1
