#!/usr/bin/env python3
"""Preview an M-Pesa PDF statement against a local finance workbook.

This command never writes the workbook. Approve and apply imports in the local
R dashboard, which uses the shared finance_workflow operations.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path
from typing import Callable

from finance_workflow.models import ChangePreview
from finance_workflow.operations import preview_import


def _render_preview(preview: ChangePreview) -> None:
    print("Change preview")
    if not preview.row_proposals:
        print("- No proposed transaction rows")

    for index, proposal in enumerate(preview.row_proposals, start=1):
        after = proposal.after
        date_value = after.get("Date")
        income = after.get("Income")
        expenses = after.get("Expenses")
        direction = f"income {income}" if income is not None else f"expense {expenses}" if expenses is not None else "amount unresolved"
        print(
            f"{index}. {proposal.destination_sheet}: date={date_value} "
            f"description={after.get('Description')!r} {direction} "
            f"category={after.get('Category')!r}"
        )
        print(f"   Category rationale: {proposal.category_rationale or 'Manual review required'}")
        if proposal.duplicate_candidate:
            print("   Duplicate candidate: requires explicit import or skip decision")

    for issue in preview.issues:
        print(f"! [{issue.severity}] {issue.code}: {issue.message}")


def run_cli(
    argv: list[str] | None = None,
    *,
    interactive: bool | None = None,
    password_prompt: Callable[[str], str] = getpass.getpass,
) -> int:
    parser = argparse.ArgumentParser(description="Preview M-Pesa statement rows. Apply them in the local R dashboard.")
    parser.add_argument("--statement", type=Path, required=True, help="One explicit M-Pesa PDF statement")
    parser.add_argument("--workbook", type=Path, required=True, help="Existing local finance workbook")
    args = parser.parse_args(argv)

    statement: Path = args.statement
    workbook: Path = args.workbook

    if not statement.is_file():
        print(f"Statement is not a file: {statement}", file=sys.stderr)
        return 2
    if not workbook.is_file():
        print(f"Workbook is missing or is not a file: {workbook}", file=sys.stderr)
        return 2

    is_interactive = sys.stdin.isatty() if interactive is None else interactive
    preview = preview_import(statement, workbook)
    # The password is typed at a prompt only. It is never a command-line argument or a setting.
    if is_interactive and any(issue.code == "password_required" for issue in preview.issues):
        preview = preview_import(
            statement,
            workbook,
            password_provider=lambda: password_prompt("PDF password: "),
        )

    _render_preview(preview)
    print("Preview only; no workbook changes were made. Apply approved imports in the R dashboard.")
    return 0


def run_migration_cli(argv: list[str] | None = None, *, interactive: bool | None = None) -> int:
    """Preview or create a separate migration candidate without selecting it active."""
    parser = argparse.ArgumentParser(description="Preview or create a reversible legacy workbook migration")
    parser.add_argument("--source", type=Path, required=True, help="Existing source workbook; never modified")
    parser.add_argument("--candidate", type=Path, required=True, help="Distinct candidate workbook path")
    parser.add_argument("--create", action="store_true", help="Request separate candidate creation")
    parser.add_argument("--confirm", choices=("yes", "no"), help="Explicit candidate confirmation")
    parser.add_argument("--taxonomy-json", type=Path, help="Local JSON taxonomy with nodes, merchants, and aliases")
    parser.add_argument("--decisions-json", type=Path, help="Local JSON owner decisions keyed by preview transaction ID")
    args = parser.parse_args(argv)

    if not args.source.is_file():
        print(f"Source workbook is missing: {args.source}", file=sys.stderr)
        return 2

    from finance_workflow.migration import (
        build_migration_candidate,
        load_migration_decisions_json,
        load_migration_taxonomy_json,
        preview_migration,
        stable_migration_transaction_id,
    )
    from finance_workflow.workbook import read_snapshot

    preview = preview_migration(args.source)
    snapshot = read_snapshot(args.source)
    conflict_count = sum(1 for group in preview.groups if group.needs_row_review)
    print("Migration preview")
    print(f"- Source rows: {preview.source_row_count}")
    print(f"- Income total: {preview.income_total:.2f}")
    print(f"- Expense total: {preview.expense_total:.2f}")
    print(f"- Conflict groups requiring row review: {conflict_count}")
    id_issue_codes = {"duplicate_transaction_id", "malformed_transaction_id"}
    if not any(issue.code in id_issue_codes for issue in preview.issues):
        print("Decision references (transaction ID — source sheet/row; no transaction values):")
        for transaction in snapshot.transactions:
            transaction_id = transaction.transaction_id or stable_migration_transaction_id(
                preview.source_fingerprint, transaction.source_sheet, transaction.source_row,
            )
            print(f"- {transaction_id} — {transaction.source_sheet}!{transaction.source_row}")
    else:
        print("- Existing Transaction ID values are invalid or duplicated; candidate creation is blocked.")
        for issue in preview.issues:
            if issue.code in id_issue_codes:
                print(f"! [{issue.code}] {issue.message}", file=sys.stderr)
    if args.decisions_json is None:
        print("No owner decision file supplied; no owner decisions were collected and a confirmed candidate remains pending/unclassified.")

    if not args.create:
        print("Preview only; source and active-workbook selection unchanged.")
        return 0

    if args.source.resolve() == args.candidate.resolve():
        print("Refusing: source and candidate must be different paths.", file=sys.stderr)
        return 2
    if args.candidate.exists():
        print("Refusing: candidate path already exists.", file=sys.stderr)
        return 2

    is_interactive = sys.stdin.isatty() if interactive is None else interactive
    if not is_interactive and args.confirm is None:
        print("Refusing --create in non-interactive mode.", file=sys.stderr)
        return 2

    confirmed = args.confirm == "yes"
    if args.confirm is None:
        answer = input("Create a separate migration candidate only? [y/N]: ").strip().casefold()
        confirmed = answer in {"y", "yes"}
    if not confirmed:
        print("Candidate creation cancelled; source unchanged.", file=sys.stderr)
        return 2

    if any(issue.code in id_issue_codes for issue in preview.issues):
        print("Candidate creation blocked; source unchanged.", file=sys.stderr)
        return 2

    taxonomy = (snapshot.taxonomy_nodes, snapshot.merchants, snapshot.merchant_aliases)
    if args.taxonomy_json is not None:
        try:
            taxonomy = load_migration_taxonomy_json(args.taxonomy_json)
        except ValueError as error:
            print(f"Candidate creation blocked: {error}.", file=sys.stderr)
            return 2

    decisions = ()
    if args.decisions_json is not None:
        try:
            decisions = load_migration_decisions_json(args.decisions_json)
        except ValueError as error:
            print(f"Candidate creation blocked: {error}.", file=sys.stderr)
            return 2

    result = build_migration_candidate(
        args.source,
        args.candidate,
        taxonomy=taxonomy[0],
        merchants=taxonomy[1],
        aliases=taxonomy[2],
        decisions=decisions,
        confirmed=True,
    )
    if result.issues:
        print("Candidate creation blocked; source unchanged.", file=sys.stderr)
        for issue in result.issues:
            print(f"! [{issue.code}] {issue.message}", file=sys.stderr)
        return 2

    print(f"Candidate created: {args.candidate}")
    if args.decisions_json is None:
        print("The candidate has stable transaction IDs but no collected labels or owner decisions; classification remains pending/unclassified.")
    else:
        print("Only valid owner-approved decisions are approved; supplied non-approved decisions remain pending.")
    print("The source and active workbook selection are unchanged.")
    return 0


def main() -> int:
    return run_cli()


if __name__ == "__main__":
    raise SystemExit(main())
