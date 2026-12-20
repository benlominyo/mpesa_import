"""Compose previews and guarded apply operations for ledger workbooks."""

from __future__ import annotations

import json
import shutil
import tempfile
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Iterable, Mapping, Sequence

from openpyxl import load_workbook
from openpyxl.cell import MergedCell

from .categories import CategoryRule, suggest_category
from .models import (
    ApplyResult,
    ChangePreview,
    DuplicateCandidate,
    LedgerEdit,
    ImportDecision,
    RowProposal,
    ValidationIssue,
)
from .statement import parse_statement
from .taxonomy import ClassificationAssignment, ClassifierPolicy, taxonomy_fingerprint
from .workbook import is_workbook_locked, read_snapshot, workbook_fingerprint, writer_lock


def _issue(code: str, message: str, sheet: str | None = None, coordinate: str | None = None) -> ValidationIssue:
    return ValidationIssue(code=code, message=message, sheet=sheet, coordinate=coordinate)


def preview_edits(workbook_path: Path, edits: Sequence[LedgerEdit]) -> ChangePreview:
    """Build an edit preview without changing the workbook."""
    workbook_path = Path(workbook_path)
    snapshot = read_snapshot(workbook_path)
    issues: list[ValidationIssue] = list(snapshot.issues)
    proposals: list[RowProposal] = []

    if workbook_path.suffix.lower() == ".xlsm":
        issues.append(_issue("unsupported_feature", "Macro-enabled workbooks are not supported for writes"))

    for edit in edits:
        if edit.source_sheet not in [t.source_sheet for t in snapshot.transactions]:
            issues.append(_issue("source_row_not_found", f"Source row was not found: {edit.source_sheet}!{edit.source_row}", sheet=edit.source_sheet, coordinate=f"{edit.source_sheet}!{edit.source_row}"))
            continue

        transaction = next((t for t in snapshot.transactions if t.source_sheet == edit.source_sheet and t.source_row == edit.source_row), None)
        if transaction is None:
            continue
        if edit.source_sheet and f"{edit.source_sheet}!G{edit.source_row}" in snapshot.formula_managed_cells:
            issues.append(_issue("formula_managed_edit", "Formula-managed Balance cells cannot be edited", sheet=edit.source_sheet, coordinate=f"{edit.source_sheet}!G{edit.source_row}"))

        before = {
            "Month": transaction.month,
            "Date": transaction.date,
            "Description": transaction.description,
            "Category": transaction.category,
            "Income": transaction.income,
            "Expenses": transaction.expenses,
            "Balance": transaction.balance,
        }
        after = dict(before)
        allowed = {"Date", "Description", "Category", "Income", "Expenses"}
        for field, value in edit.changes.items():
            if field not in allowed:
                issues.append(_issue("readonly_field_edit", f"Field cannot be edited: {field}", sheet=edit.source_sheet, coordinate=f"{edit.source_sheet}!{edit.source_row}"))
                continue
            if field == "Category" and value not in snapshot.category_choices:
                issues.append(_issue("invalid_category", f"Category is absent from workbook vocabulary: {value}", sheet=edit.source_sheet))
            after[field] = value

        proposals.append(RowProposal(
            destination_sheet=edit.source_sheet,
            destination_row=edit.source_row,
            before=before,
            after=after,
        ))

    if not edits:
        issues.append(_issue("no_changes", "The preview contains no ledger changes"))

    return ChangePreview(
        source_fingerprint=snapshot.fingerprint_sha256,
        row_proposals=tuple(proposals),
        issues=tuple(issues),
    )


def preview_import(
    source_pdf: Path,
    workbook_path: Path,
    rules: Sequence[CategoryRule] = (),
    password_provider: Callable[[], str] | None = None,
    *,
    policy: ClassifierPolicy | None = None,
) -> ChangePreview:
    """Build a review-only import preview for one explicitly selected PDF."""
    source_pdf = Path(source_pdf)
    workbook_path = Path(workbook_path)
    snapshot = read_snapshot(workbook_path)
    issues: list[ValidationIssue] = list(snapshot.issues)

    if workbook_path.suffix.lower() == ".xlsm":
        issues.append(_issue("unsupported_feature", "Macro-enabled workbooks are not supported for writes"))

    parsed = parse_statement(source_pdf, password_provider=password_provider)
    issues.extend(parsed.issues)

    proposals: list[RowProposal] = []
    duplicates: list[DuplicateCandidate] = []

    if not snapshot.fingerprint_sha256:
        issues.append(_issue("missing_workbook", f"Workbook not found: {workbook_path}"))

    for transaction in parsed.accepted_transactions:
        timestamp = transaction.timestamp
        period = timestamp.strftime("%Y-%m")
        month = period if period in snapshot.month_sheets else timestamp.strftime("%B")
        year_month_name = f"{timestamp.year}-{timestamp.strftime('%b')}"
        if year_month_name in snapshot.month_sheets:
            month = year_month_name

        if month not in snapshot.month_sheets:
            issues.append(_issue(
                "missing_month_sheet",
                f"Import requires an existing month sheet: {month}",
                sheet=month,
            ))

        suggestion = suggest_category(
            transaction.description,
            rules,
            snapshot.category_choices,
        )
        if suggestion.category is None:
            issues.append(_issue(
                "category_review_required",
                f"Category requires manual review: {transaction.description}",
            ))

        income = abs(transaction.paid_in) if transaction.paid_in is not None else None
        expenses = abs(transaction.withdrawn) if transaction.withdrawn is not None else None

        from .labels import classify_with_approved_rules
        rule_assignment = classify_with_approved_rules(
            transaction.description,
            snapshot.merchant_aliases,
            snapshot.taxonomy_nodes,
        )
        transaction_id = str(uuid.uuid5(
            uuid.NAMESPACE_URL,
            f"{snapshot.fingerprint_sha256}|{timestamp.isoformat()}|{transaction.description}|{income}|{expenses}",
        ))

        duplicate_evidence: list[str] = []
        for existing in snapshot.transactions:
            existing_date = existing.date
            if isinstance(existing_date, datetime):
                date_text = existing_date.strftime("%Y-%m-%d")
            elif isinstance(existing_date, date):
                date_text = existing_date.isoformat()
            else:
                date_text = str(existing_date or "")

            if date_text == timestamp.strftime("%Y-%m-%d"):
                duplicate_evidence.append("date")
            if existing.description.casefold() == transaction.description.casefold():
                duplicate_evidence.append("description")
            if existing.income is not None and income is not None and abs(existing.income - income) < 0.005:
                duplicate_evidence.append("income")
            if existing.expenses is not None and expenses is not None and abs(existing.expenses - expenses) < 0.005:
                duplicate_evidence.append("expense")

        proposal_index = len(proposals)
        is_duplicate = bool(duplicate_evidence)
        if is_duplicate:
            issues.append(_issue(
                "duplicate_review_required",
                f"Duplicate candidate requires an import/skip decision (evidence: {', '.join(dict.fromkeys(duplicate_evidence))})",
            ))

        proposals.append(RowProposal(
            destination_sheet=month,
            destination_row=0,
            before={},
            after={
                "Month": month,
                "Date": timestamp,
                "Description": transaction.description,
                "Category": suggestion.category,
                "Income": income,
                "Expenses": expenses,
                "Balance": transaction.balance,
                "Receipt No": transaction.receipt_number,
                "Transaction ID": transaction_id,
            },
            classification=rule_assignment,
            category_rationale=suggestion.reason,
            duplicate_candidate=is_duplicate,
        ))
        if is_duplicate:
            duplicates.append(DuplicateCandidate(
                receipt_number=transaction.receipt_number,
                evidence=", ".join(dict.fromkeys(duplicate_evidence)),
                proposal_index=proposal_index,
            ))

    if parsed.accepted_transactions:
        pass

    return ChangePreview(
        source_fingerprint=snapshot.fingerprint_sha256,
        row_proposals=tuple(proposals),
        duplicate_candidates=tuple(duplicates),
        issues=tuple(issues),
        taxonomy_fingerprint=taxonomy_fingerprint(snapshot.taxonomy_nodes, snapshot.merchant_aliases),
    )


def resolve_import_decisions(preview: ChangePreview, decisions: Sequence[ImportDecision]) -> ChangePreview:
    """Stage explicit owner decisions into a new immutable preview."""
    if not preview.taxonomy_fingerprint:
        return preview

    proposals = list(preview.row_proposals)
    duplicates = list(preview.duplicate_candidates)
    for decision in decisions:
        if decision.duplicate_decision in {"import", "skip"}:
            index = decision.proposal_index
            if index is None and decision.transaction_id:
                matches = [i for i, candidate in enumerate(duplicates) if proposal_index_matches_candidate(preview, candidate, decision.transaction_id)]
                index = matches[0] if len(matches) == 1 else None
            if index is not None:
                for candidate_index, candidate in enumerate(duplicates):
                    if candidate.proposal_index == index:
                        duplicates[candidate_index] = DuplicateCandidate(
                            candidate.receipt_number,
                            candidate.evidence,
                            candidate.proposal_index,
                            decision.duplicate_decision,
                        )

    for decision in decisions:
        index = decision.proposal_index
        if index is None and decision.transaction_id:
            proposal_matches = [i for i, proposal in enumerate(proposals) if proposal.after.get("Transaction ID") == decision.transaction_id]
            index = proposal_matches[0] if len(proposal_matches) == 1 else None
        if index is None or index < 0 or index >= len(proposals):
            continue
        if not decision.owner_approved:
            continue

        proposal = proposals[index]
        assignment = ClassificationAssignment(
            decision.transaction_id or str(proposal.after.get("Transaction ID") or ""),
            decision.flow_id,
            decision.purpose_leaf_id,
            tuple(decision.tag_ids),
            decision.merchant_id,
            "manual",
            1.0,
            "Explicit owner decision",
            "owner-approved",
        )
        proposals[index] = RowProposal(
            proposal.destination_sheet,
            proposal.destination_row,
            before=proposal.before,
            after=proposal.after,
            category_rationale=proposal.category_rationale,
            duplicate_candidate=proposal.duplicate_candidate,
            approved=True,
            classification=assignment,
        )

    return ChangePreview(
        source_fingerprint=preview.source_fingerprint,
        row_proposals=tuple(proposals),
        duplicate_candidates=tuple(duplicates),
        issues=preview.issues,
        taxonomy_fingerprint=preview.taxonomy_fingerprint,
        table_proposals=preview.table_proposals,
    )


def apply_preview(workbook_path: Path, preview: ChangePreview, *, confirmed: bool) -> ApplyResult:
    """The only workbook-writing entry point for CLI and R workflows."""
    workbook_path = Path(workbook_path)

    if not confirmed:
        return ApplyResult(False, "Preview requires explicit confirmation", (
            _issue("confirmation_required", "The user must confirm the preview before apply"),
        ))

    if workbook_path.exists() and workbook_fingerprint(workbook_path) != preview.source_fingerprint:
        issue = _issue("stale_fingerprint", "Workbook changed after preview")
        return ApplyResult(False, "Stale workbook preview", (issue,))

    if preview.taxonomy_fingerprint:
        snapshot = read_snapshot(workbook_path)
        current_taxonomy = taxonomy_fingerprint(snapshot.taxonomy_nodes, snapshot.merchant_aliases)
        if current_taxonomy != preview.taxonomy_fingerprint:
            issue = _issue("stale_taxonomy_fingerprint", "Taxonomy changed after preview")
            return ApplyResult(False, "Stale taxonomy preview", (issue,))

    unresolved_purpose = []
    for proposal in preview.row_proposals:
        assignment = getattr(proposal, "classification", None)
        if assignment is not None:
            if assignment.review_status != "owner-approved" or not assignment.purpose_leaf_id:
                unresolved_purpose.append(proposal)
    if unresolved_purpose:
        issue = _issue("purpose_review_required", "Every import row requires an owner-approved Purpose")
        return ApplyResult(False, "Purpose review is required", (issue,))

    skipped_indexes = {candidate.proposal_index for candidate in preview.duplicate_candidates if candidate.decision == "skip"}
    for proposal_index, proposal in enumerate(preview.row_proposals):
        if proposal_index in skipped_indexes:
            continue

    applicable_rows = [proposal for index, proposal in enumerate(preview.row_proposals) if index not in skipped_indexes]
    if preview.row_proposals and not applicable_rows:
        issue = _issue("no_apply_rows", "Every proposed row was skipped")
        return ApplyResult(False, "No rows to apply", (issue,))

    unresolved_duplicates = [candidate for candidate in preview.duplicate_candidates if candidate.decision not in {"import", "skip"}]
    if unresolved_duplicates:
        issue = _issue("duplicate_review_required", "Every duplicate candidate requires an import or skip decision")
        return ApplyResult(False, "Duplicate decisions are required", (issue,))

    blocking_codes = {
        "missing_workbook", "unreadable_workbook", "unknown_ledger_schema",
        "unsupported_feature", "no_changes", "missing_month_sheet",
        "category_review_required", "invalid_category", "readonly_field_edit",
        "formula_managed_edit", "source_row_not_found", "duplicate_review_required",
        "malformed_transaction", "statement_header_missing", "missing_amount",
        "password_required", "incorrect_password", "malformed_pdf", "unsupported_file",
    }
    blocking = [issue for issue in preview.issues if issue.code in blocking_codes or issue.severity == "error"]
    if blocking:
        return ApplyResult(False, "Preview is blocked by unresolved issues", tuple(blocking))

    if not workbook_path.exists():
        issue = _issue("missing_workbook", f"Workbook not found: {workbook_path}")
        return ApplyResult(False, "Workbook is missing", (issue,))

    if workbook_fingerprint(workbook_path) != preview.source_fingerprint:
        issue = _issue("stale_fingerprint", "Workbook changed after preview")
        return ApplyResult(False, "Stale workbook preview", (issue,))

    if is_workbook_locked(workbook_path):
        issue = _issue("workbook_locked", "Workbook is open or held by another writer")
        return ApplyResult(False, "Workbook is locked", (issue,))

    if workbook_path.suffix.lower() == ".xlsm":
        issue = _issue("unsupported_feature", "Macro-enabled workbooks are not supported")
        return ApplyResult(False, "Unsupported workbook feature", (issue,))

    backup_dir = workbook_path.parent / "backups" / workbook_path.stem
    backup_dir.mkdir(parents=True, exist_ok=True)
    temp_path: Path | None = None

    try:
        with writer_lock(workbook_path):
            if workbook_fingerprint(workbook_path) != preview.source_fingerprint:
                return ApplyResult(False, "Workbook changed during apply", (
                    _issue("stale_fingerprint", "Workbook changed after preview"),
                ))

            timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            backup_path = backup_dir / f"{workbook_path.stem}-{timestamp}.xlsx"
            shutil.copy2(workbook_path, backup_path)

            temp_handle = tempfile.NamedTemporaryFile(
                prefix=".finance-preview-",
                suffix=".xlsx",
                dir=workbook_path.parent,
                delete=False,
            )
            temp_path = Path(temp_handle.name)
            temp_handle.close()

            workbook = load_workbook(workbook_path, data_only=False)
            try:
                for proposal in preview.row_proposals:
                    sheet = workbook[proposal.destination_sheet]
                    if proposal.destination_row:
                        target_row = proposal.destination_row
                    else:
                        header_row = 1
                        for row in range(1, sheet.max_row + 1):
                            if all(str(sheet.cell(row, column).value).strip().lower() == str(name).lower()
                                   for column, name in zip(range(1, 9), ("Month", "Date", "Description", "Category", "Income", "Expenses", "Balance", "Transaction ID"))
                                   if sheet.cell(row, column).value is not None):
                                header_row = row
                                break
                        target_row = header_row + 1
                        for candidate_row in range(header_row + 1, sheet.max_row + 1):
                            if not any(sheet.cell(candidate_row, column).value is not None for column in range(1, 9)):
                                target_row = candidate_row
                                break
                        else:
                            target_row = sheet.max_row + 1

                    for column, name in enumerate(("Month", "Date", "Description", "Category", "Income", "Expenses", "Balance", "Transaction ID"), start=1):
                        if name in proposal.after:
                            value = proposal.after[name]
                            cell = sheet.cell(target_row, column)
                            if not isinstance(cell, MergedCell) and (value is None or isinstance(value, (bool, int, float, str, date, datetime))):
                                cell.value = value
                    fact_headers = ("Month", "Date", "Description", "Category", "Income", "Expenses", "Balance", "Transaction ID")
                    balance_cell = sheet.cell(target_row, 7)
                    if not isinstance(balance_cell, MergedCell):
                        balance_cell.value = f"=SUM($E$4:E{target_row})-SUM($F$4:F{target_row})"

                    if proposal.destination_row == 0 and not proposal.after.get("Transaction ID"):
                        sheet.cell(target_row, 8).value = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{preview.source_fingerprint}|{target_row}|{proposal.after.get('Description', '')}"))

                    if not proposal.destination_row:
                        balance_cell = sheet.cell(target_row, 7)
                        if not isinstance(balance_cell, MergedCell):
                            balance_cell.value = f"=SUM($E$4:E{target_row})-SUM($F$4:F{target_row})"

                        for table in sheet.tables.values():
                            ref = table.ref
                            if ":" in ref:
                                start, end = ref.split(":", 1)
                                end_row = int("".join(filter(str.isdigit, end)))
                                if target_row > end_row:
                                    table.ref = f"{start}:{end[0]}{target_row}" if end[0].isalpha() else f"{start}:G{target_row}"

                for table_proposal in preview.table_proposals:
                    if table_proposal.sheet_name != "Monthly Analysis" or table_proposal.table_name != "MonthlyAnalysisTable":
                        continue
                    sheet = workbook[table_proposal.sheet_name]
                    headers = ("Period", "Income", "Expenses", "Net", "Unknown Purpose Expense", "Purpose Coverage", "Notes", "Generated At", "Taxonomy Version")
                    for column, header in enumerate(headers, start=1):
                        sheet.cell(1, column).value = header
                    for row in range(2, sheet.max_row + 1):
                        for column in range(1, 10):
                            sheet.cell(row, column).value = None
                    for row_index, row in enumerate(table_proposal.rows, start=2):
                        for column, header in enumerate(headers, start=1):
                            sheet.cell(row_index, column).value = row.get(header)
                    if table_proposal.rows:
                        sheet.tables[table_proposal.table_name].ref = f"A1:I{len(table_proposal.rows) + 1}"

                workbook.save(temp_path)
            finally:
                workbook.close()

            post_schema = read_snapshot(temp_path)
            if post_schema.issues:
                temp_path.unlink(missing_ok=True)
                return ApplyResult(False, "Temporary workbook failed validation", tuple(post_schema.issues), str(backup_path))

            os_replace = getattr(__import__("os"), "replace")
            os_replace(temp_path, workbook_path)

            log_dir = workbook_path.parent.parent / "local-data"
            log_dir.mkdir(parents=True, exist_ok=True)
            log_path = log_dir / "import-log.jsonl"
            record = {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "source_basename": source_pdf_name(preview),
                "row_count": len(preview.row_proposals),
                "duplicate_count": len(preview.duplicate_candidates),
                "result": "success",
            }
            with log_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, sort_keys=True) + "\n")

            return ApplyResult(True, "Workbook updated successfully", backup_path=str(backup_path))
    except Exception as exc:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
        return ApplyResult(False, f"Write failed safely: {exc}", (
            _issue("write_failed", f"Original workbook was retained. Backup location: {backup_dir}"),
        ), str(backup_dir) if backup_dir.exists() else None)


def source_pdf_name(preview: ChangePreview) -> str:
    """Return a privacy-safe placeholder for audit metadata."""
    return "selected-pdf"
