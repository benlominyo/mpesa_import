"""Synchronous adapters from HTTP DTOs to finance_workflow operations."""

from __future__ import annotations

import hashlib
import logging
import os
import tempfile
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import BinaryIO, Iterable, Mapping

from ..analytics import _suppressed_food_report, active_purpose_leaves_under, build_food_share, discover_clusters
from ..guarded_write import WORKBOOK_LOCKED_MESSAGE
from ..label_changes import FieldEdit, LabelChange, LabelChangeSet, apply_label_changes, check_label_changes
from ..label_groups import build_label_groups
from ..labels import validate_import_assignment
from ..models import ChangePreview, ClassificationSuggestion, ImportDecision
from ..operations import apply_preview, preview_import, resolve_import_decisions
from ..saved_terms import delete_saved_term, list_saved_terms
from ..sqlite_store import (
    DEFAULT_SQLITE_PATH,
    TransactionFilters,
    cache_status,
    query_monthly_sql,
    query_transactions,
    refresh_from_snapshot,
    to_minor_units,
)
from ..trends import filter_transactions, monthly_trends, unusual_expenses
from ..taxonomy import ClassificationAssignment, Merchant, TaxonomyNode, taxonomy_fingerprint
from ..taxonomy_additions import TaxonomyAdditions, merged_registries, validate_additions
from ..workbook import read_snapshot, workbook_fingerprint
from .previews import PreviewBusy, PreviewExpired, PreviewRegistry, PreviewRejected, PreviewSession, PreviewUnavailable
from .schemas import (
    ApplyResponse,
    AssignmentDecision,
    Choice,
    ClusterSummary,
    DeleteTermRequest,
    DeleteTermResponse,
    FoodShareResponse,
    ImportPreview,
    ImportRow,
    LabelGroupOut,
    LabelGroupPage,
    LedgerChangeRequest,
    LedgerChangeResponse,
    LedgerIssue,
    MonthlyAnalytics,
    MonthTrendResponse,
    TrendsResponse,
    UnusualExpenseResponse,
    NewEntry,
    PreviewBlocker,
    PreviewIssue,
    SavedTermList,
    SavedTermOut,
    Suggestion,
    TaxonomyNodeResponse,
    TaxonomyResponse,
    TransactionPage,
    WorkbookStatus,
)

MAX_PDF_BYTES = 25 * 1024 * 1024
logger = logging.getLogger(__name__)
UPLOAD_CHUNK_BYTES = 64 * 1024


def additions_from_entries(entries: list[NewEntry]) -> TaxonomyAdditions:
    # A parented merchant is mapped as a node so validate_additions rejects it (hierarchy_not_allowed).
    nodes = tuple(
        TaxonomyNode(e.id, e.dimension, e.display_name, e.parent_id, True)
        for e in entries if e.dimension != "merchant" or e.parent_id is not None
    )
    merchants = tuple(
        Merchant(e.id, e.display_name, True)
        for e in entries if e.dimension == "merchant" and e.parent_id is None
    )
    return TaxonomyAdditions(nodes, merchants)


def _entries_from_additions(additions: TaxonomyAdditions | None) -> list[NewEntry]:
    additions = additions or TaxonomyAdditions()
    return [NewEntry(id=n.label_id, dimension=n.dimension, display_name=n.display_name, parent_id=n.parent_id) for n in additions.nodes] + [
        NewEntry(id=m.merchant_id, dimension="merchant", display_name=m.display_name, parent_id=None) for m in additions.merchants
    ]


_LEDGER_MESSAGES = {
    "stale_change": "The workbook changed after these choices were loaded. Reload and try again.",
    "unknown_transaction": "A change refers to a transaction that is not in the workbook.",
    "duplicate_change": "A transaction appears more than once in the change set.",
    "too_many_changes": "Too many label changes in one request.",
    "no_changes": "There are no changes to apply.",
    "merchant_alias_conflict": "The chosen Merchant conflicts with an existing description match.",
    "invalid_merchant_alias": "The transaction has no usable description for a Merchant.",
    "workbook_locked": WORKBOOK_LOCKED_MESSAGE,
    "unsupported_feature": "Macro-enabled workbooks (.xlsm) are not supported.",
    "invalid_name": "A new entry has a name that is not allowed.",
    "duplicate_name": "A new entry has the same name as an existing one.",
    "parent_has_labels": "A new Purpose cannot be placed under a Purpose that already has transactions.",
    "no_field_change": "The edit does not change the row.",
    "date_outside_sheet_period": "The new date is outside the month of the row's sheet. A row cannot move to another month.",
    "invalid_description": "Descriptions must be 1–1000 characters, without control characters, and cannot start with =.",
    "invalid_amount": "Enter an income or an expense of 0 or more, up to 10,000,000,000.00.",
    "edit_conflict": "A row's description and its Merchant cannot be changed in the same request.",
}
_LEDGER_FALLBACK = "This change needs correction before apply."
_TERM_MESSAGES = {
    "stale_change": "The workbook changed after this list was loaded. Reload and try again.",
    "term_not_found": "This term is no longer in the workbook.",
    "term_has_children": "This Purpose has sub-categories. Delete those first.",
    "workbook_locked": WORKBOOK_LOCKED_MESSAGE,
    "unsupported_feature": _LEDGER_MESSAGES["unsupported_feature"],
}


class ApiServiceError(Exception):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


@dataclass
class ApplyOutcome:
    response: ApplyResponse


def _safe_issue(issue) -> PreviewIssue:
    severity = issue.severity if issue.severity in {"info", "warning", "error"} else "error"
    code = issue.code if isinstance(issue.code, str) and issue.code.isidentifier() else "review_required"
    if code == "duplicate_review_required":
        message = "A possible duplicate needs an explicit Import or Skip choice."
        severity = "warning"
    elif severity == "info":
        message = "Informational item in this preview."
    else:
        message = "This preview contains an item that needs correction before apply."
    return PreviewIssue(code=code[:80], severity=severity, message=message)


def _date_iso(value: object) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str):
        return value[:10]
    return "1970-01-01"


def _assignment_decision(transaction_id: str, assignment: object, duplicate_decision: str | None) -> AssignmentDecision | None:
    if not isinstance(assignment, ClassificationAssignment) or assignment.review_status != "owner-approved":
        return None
    return AssignmentDecision(
        transaction_id=transaction_id,
        purpose_leaf_id=assignment.purpose_leaf_id,
        flow_id=assignment.flow_id,
        tag_ids=list(assignment.tag_ids),
        merchant_id=assignment.merchant_id,
        owner_approved=True,
        duplicate_decision=duplicate_decision,
    )


def _row_decision_index(preview: ChangePreview) -> dict[str, int]:
    result: dict[str, int] = {}
    for index, proposal in enumerate(preview.row_proposals):
        tx_id = proposal.after.get("Transaction ID")
        if isinstance(tx_id, str) and tx_id and tx_id not in result:
            result[tx_id] = index
    return result


class FinanceApiService:
    def __init__(self, workbook_path: Path | str, sqlite_path: Path | str = DEFAULT_SQLITE_PATH):
        self.workbook_path = Path(workbook_path).expanduser().resolve(strict=False)
        self.sqlite_path = Path(sqlite_path).expanduser().resolve(strict=False)
        self.previews = PreviewRegistry()
        self._rebuild_required = False
        self._snapshot_cache = None

    def snapshot(self):
        # Hashing is fast; a full openpyxl parse takes seconds, so reuse it while the bytes are unchanged.
        try:
            fingerprint = workbook_fingerprint(self.workbook_path)
        except OSError:
            fingerprint = None
        cached = self._snapshot_cache
        if fingerprint and cached is not None and cached.fingerprint_sha256 == fingerprint:
            return cached
        snapshot = read_snapshot(self.workbook_path)
        self._snapshot_cache = snapshot if snapshot.fingerprint_sha256 else None
        if not snapshot.fingerprint_sha256:
            raise ApiServiceError(409, "workbook_unavailable", "The configured workbook is unavailable or invalid.")
        return snapshot

    def _snapshot_taxonomy_fingerprint(self, snapshot) -> str:
        return taxonomy_fingerprint(snapshot.taxonomy_nodes, snapshot.merchant_aliases)

    def status(self) -> WorkbookStatus:
        try:
            snapshot = self.snapshot()
        except ApiServiceError:
            return WorkbookStatus(
                ready=False,
                fingerprint=None,
                taxonomy_fingerprint=None,
                transaction_count=0,
                cache_status="missing",
            )
        taxonomy_fp = self._snapshot_taxonomy_fingerprint(snapshot)
        status = cache_status(self.sqlite_path, snapshot.fingerprint_sha256, taxonomy_fp)
        if self._rebuild_required:
            status = "rebuild_required"
        return WorkbookStatus(
            ready=not any(issue.severity == "error" for issue in snapshot.issues),
            fingerprint=snapshot.fingerprint_sha256,
            taxonomy_fingerprint=taxonomy_fp,
            transaction_count=len(snapshot.transactions),
            cache_status=status,
        )

    def refresh(self) -> dict[str, object]:
        snapshot = self.snapshot()
        if any(issue.severity == "error" for issue in snapshot.issues):
            raise ApiServiceError(409, "workbook_invalid", "The workbook failed validation; the local index was not changed.")
        taxonomy_fp = self._snapshot_taxonomy_fingerprint(snapshot)
        try:
            result = refresh_from_snapshot(self.sqlite_path, snapshot, taxonomy_fp)
        except Exception as exc:
            raise ApiServiceError(503, "cache_refresh_failed", "Workbook is unchanged; the local index could not be refreshed.") from exc
        self._rebuild_required = False
        return {
            "cache_status": "current",
            "fingerprint": result.fingerprint,
            "taxonomy_fingerprint": result.taxonomy_fingerprint,
            "transaction_count": result.transaction_count,
        }

    def _require_current_cache(self, snapshot) -> None:
        taxonomy_fp = self._snapshot_taxonomy_fingerprint(snapshot)
        status = cache_status(self.sqlite_path, snapshot.fingerprint_sha256, taxonomy_fp)
        if self._rebuild_required or status != "current":
            raise ApiServiceError(409, "cache_stale", "Refresh the local index before querying ledger data.")

    def transactions(self, *, page: int, page_size: int, period: str | None, review_status: str | None, q: str | None) -> TransactionPage:
        snapshot = self.snapshot()
        self._require_current_cache(snapshot)
        result = query_transactions(
            self.sqlite_path,
            TransactionFilters(page=page, page_size=page_size, period=period, review_status=review_status, q=q),
        )
        return TransactionPage(**{
            "items": [dict(item) for item in result.items],
            "page": result.page,
            "page_size": result.page_size,
            "total": result.total,
        })

    def taxonomy(self) -> TaxonomyResponse:
        snapshot = self.snapshot()
        active = [node for node in snapshot.taxonomy_nodes if node.active]
        purpose = [node for node in active if node.dimension == "purpose"]
        by_parent: dict[str | None, list] = {}
        for node in purpose:
            by_parent.setdefault(node.parent_id, []).append(node)

        def build(node, ancestors: frozenset[str]) -> TaxonomyNodeResponse:
            if node.label_id in ancestors:
                return TaxonomyNodeResponse(
                    label_id=node.label_id, display_name=node.display_name,
                    parent_id=node.parent_id, active=node.active, children=[],
                )
            next_ancestors = ancestors | {node.label_id}
            children = [
                build(child, next_ancestors)
                for child in sorted(by_parent.get(node.label_id, []), key=lambda item: (item.display_name.casefold(), item.label_id))
            ]
            return TaxonomyNodeResponse(
                label_id=node.label_id, display_name=node.display_name,
                parent_id=node.parent_id, active=node.active, children=children,
            )

        roots = [
            build(node, frozenset())
            for node in sorted(by_parent.get(None, []), key=lambda item: (item.display_name.casefold(), item.label_id))
        ]
        return TaxonomyResponse(
            purpose_tree=roots,
            # Only root Flows and Tags: label validation rejects nested ones.
            flow_choices=[Choice(id=node.label_id, display_name=node.display_name) for node in sorted(active, key=lambda item: item.display_name.casefold()) if node.dimension == "flow" and node.parent_id is None],
            tag_choices=[Choice(id=node.label_id, display_name=node.display_name) for node in sorted(active, key=lambda item: item.display_name.casefold()) if node.dimension == "tag" and node.parent_id is None],
            merchant_choices=[Choice(id=item.merchant_id, display_name=item.display_name) for item in sorted(snapshot.merchants, key=lambda item: item.display_name.casefold()) if item.active],
            taxonomy_fingerprint=self._snapshot_taxonomy_fingerprint(snapshot),
        )

    def create_preview(self, upload: BinaryIO) -> ImportPreview:
        snapshot = self.snapshot()
        digest = hashlib.sha256()
        total = 0
        temp_path: Path | None = None
        try:
            fd, raw_path = tempfile.mkstemp(prefix="finance-review-", suffix=".pdf")
            temp_path = Path(raw_path)
            # mkstemp already creates the file owner-only on POSIX; os.fchmod does not exist on Windows.
            if hasattr(os, "fchmod"):
                os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as target:
                while True:
                    chunk = upload.read(UPLOAD_CHUNK_BYTES)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_PDF_BYTES:
                        raise ApiServiceError(413, "upload_too_large", "PDF uploads must not exceed 25 MiB.")
                    digest.update(chunk)
                    target.write(chunk)
                target.flush()
            with temp_path.open("rb") as source:
                pdf_signature = source.read(5)
            if total < 5 or pdf_signature != b"%PDF-":
                raise ApiServiceError(422, "invalid_pdf", "The selected file is not a readable PDF statement.")
            preview = preview_import(temp_path, self.workbook_path)
        except ApiServiceError:
            raise
        except Exception as exc:
            raise ApiServiceError(422, "preview_failed", "The statement could not be parsed into a review preview.") from exc
        finally:
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass

        try:
            session = self.previews.create(preview, digest.hexdigest())
        except PreviewBusy as exc:
            raise ApiServiceError(503, "preview_capacity_reached", "Too many active previews; close or wait for an existing preview.") from exc
        return self.preview_response(session)

    def get_preview(self, preview_id) -> ImportPreview:
        try:
            return self.preview_response(self.previews.get(preview_id))
        except PreviewUnavailable as exc:
            raise ApiServiceError(404, "preview_not_found", "This preview is unavailable or has expired.") from exc

    def _current_preview_session(self, preview_id, source_fingerprint: str, taxonomy_fp: str) -> tuple[PreviewSession, object]:
        try:
            session = self.previews.get(preview_id)
        except PreviewUnavailable as exc:
            raise ApiServiceError(404, "preview_not_found", "This preview is unavailable or has expired.") from exc
        # Before the fingerprint checks: a successful apply changes the workbook
        # fingerprint, and "stale" would wrongly invite a re-import.
        if session.consumed or session.applying:
            raise ApiServiceError(409, "preview_consumed", "This preview has expired or has already had an apply attempt.")
        if session.preview.source_fingerprint != source_fingerprint or session.preview.taxonomy_fingerprint != taxonomy_fp:
            raise ApiServiceError(409, "stale_preview", "The reviewed source or taxonomy fingerprint does not match this preview.")
        snapshot = self.snapshot()
        if (
            snapshot.fingerprint_sha256 != session.preview.source_fingerprint
            or self._snapshot_taxonomy_fingerprint(snapshot) != session.preview.taxonomy_fingerprint
        ):
            raise ApiServiceError(409, "stale_preview", "The workbook or taxonomy changed; create a new preview.")
        return session, snapshot

    def resolve(self, preview_id, request) -> ImportPreview:
        session, snapshot = self._current_preview_session(
            preview_id, request.source_fingerprint, request.taxonomy_fingerprint,
        )
        if session.consumed:
            raise ApiServiceError(409, "preview_consumed", "This preview can no longer be changed.")
        additions = additions_from_entries(request.new_entries)
        if validate_additions(additions, snapshot):
            raise ApiServiceError(422, "invalid_new_entry", "A new Purpose, Flow, Tag or Merchant is invalid or duplicates an existing one.")
        registry_nodes, registry_merchants = merged_registries(snapshot, additions)
        tx_to_index = _row_decision_index(session.preview)
        duplicate_indexes = {item.proposal_index for item in session.preview.duplicate_candidates}
        ledger_ids = {tx.transaction_id for tx in snapshot.transactions if tx.transaction_id}
        seen: set[str] = set()
        domain_decisions: list[ImportDecision] = []
        for decision in request.decisions:
            if decision.transaction_id in seen or decision.transaction_id not in tx_to_index:
                raise ApiServiceError(422, "invalid_decision", "A decision refers to an unknown or repeated preview row.")
            seen.add(decision.transaction_id)
            index = tx_to_index[decision.transaction_id]
            if decision.left_out and (decision.owner_approved or decision.duplicate_decision is not None):
                raise ApiServiceError(422, "invalid_decision", "A left-out row cannot also receive an approved assignment or a duplicate choice.")
            if decision.duplicate_decision is not None and index not in duplicate_indexes:
                raise ApiServiceError(422, "invalid_decision", "A duplicate choice was provided for a row without duplicate evidence.")
            if decision.duplicate_decision == "import" and decision.transaction_id in ledger_ids:
                raise ApiServiceError(422, "duplicate_in_ledger", "A row marked Import is already in the ledger. Choose Skip for it.")
            if decision.duplicate_decision == "skip" and decision.owner_approved:
                raise ApiServiceError(422, "invalid_decision", "A skipped row cannot also receive an approved assignment.")
            if decision.owner_approved:
                assignment = ClassificationAssignment(
                    transaction_id=decision.transaction_id,
                    flow_id=decision.flow_id,
                    purpose_leaf_id=decision.purpose_leaf_id,
                    tag_ids=tuple(decision.tag_ids),
                    merchant_id=decision.merchant_id,
                    assignment_method="manual",
                    confidence=1.0,
                    rationale="Explicit owner decision",
                    review_status="owner-approved",
                )
                if validate_import_assignment(assignment, registry_nodes, registry_merchants):
                    raise ApiServiceError(422, "invalid_decision", "The selected Purpose, Flow, Tag, or Merchant is not active and valid.")
            domain_decisions.append(ImportDecision(
                transaction_id=decision.transaction_id,
                proposal_index=index,
                flow_id=decision.flow_id,
                purpose_leaf_id=decision.purpose_leaf_id,
                tag_ids=tuple(decision.tag_ids),
                merchant_id=decision.merchant_id,
                owner_approved=decision.owner_approved,
                duplicate_decision=decision.duplicate_decision,
                left_out=decision.left_out,
            ))
        updated = resolve_import_decisions(session.preview, domain_decisions, additions)
        try:
            session = self.previews.resolve(preview_id, updated)
        except PreviewUnavailable as exc:
            raise ApiServiceError(409, "preview_consumed", "This preview can no longer be changed.") from exc
        return self.preview_response(session)

    def _is_can_apply(self, preview: ChangePreview) -> bool:
        return not self._blockers(preview)

    def _blockers(self, preview: ChangePreview) -> list[PreviewBlocker]:
        """Every reason Apply is off, so the list and can_apply cannot disagree."""
        if not preview.row_proposals:
            return [PreviewBlocker(transaction_id=None, code="no_rows", message="This statement has no rows to import.")]
        left_out = preview.left_out_indexes
        decisions = {item.proposal_index: item.decision for item in preview.duplicate_candidates if item.proposal_index not in left_out}
        skipped = {index for index, decision in decisions.items() if decision == "skip"} | left_out
        blockers: list[PreviewBlocker] = []
        for index, item in enumerate(preview.row_proposals):
            if index in left_out:
                continue
            tx_id = str(item.after.get("Transaction ID") or "")[:128] or None
            undecided = decisions.get(index) not in {"import", "skip"} if index in decisions else bool(item.duplicate_candidate)
            if undecided:
                blockers.append(PreviewBlocker(transaction_id=tx_id, code="duplicate_undecided", message="Choose Import or Skip for this possible duplicate."))
            if index in skipped:
                continue
            assignment = item.classification
            if not isinstance(assignment, ClassificationAssignment) or assignment.review_status != "owner-approved" or not assignment.purpose_leaf_id:
                blockers.append(PreviewBlocker(transaction_id=tx_id, code="not_approved", message="Approve a Purpose for this row, or leave it out."))
        if len(skipped) >= len(preview.row_proposals):
            blockers.append(PreviewBlocker(transaction_id=None, code="nothing_to_import", message="Every row is skipped or left out, so there is nothing to import."))
        blockers.extend(
            PreviewBlocker(transaction_id=None, code="error_issue", message="This preview contains an item that needs correction before apply.")
            for issue in preview.issues if issue.severity == "error" and issue.code != "duplicate_review_required"
        )
        return blockers

    def preview_response(self, session: PreviewSession) -> ImportPreview:
        preview = session.preview
        blockers = self._blockers(preview)
        duplicate_by_index = {item.proposal_index: item for item in preview.duplicate_candidates}
        rows: list[ImportRow] = []
        for index, proposal in enumerate(preview.row_proposals):
            values = proposal.after
            tx_id = str(values.get("Transaction ID") or "")
            assignment = proposal.classification
            duplicate = duplicate_by_index.get(index)
            hint = proposal.suggestion
            suggestion = None
            if isinstance(hint, ClassificationSuggestion):
                suggestion = Suggestion(
                    purpose_leaf_id=hint.purpose_leaf_id,
                    flow_id=hint.flow_id,
                    tag_ids=list(hint.tag_ids),
                    merchant_id=hint.merchant_id,
                    assignment_method=hint.assignment_method,
                    confidence=hint.confidence,
                    rationale=hint.rationale[:300],
                    support_by_facet=dict(hint.support_by_facet),
                    evaluation_by_facet=dict(hint.evaluation_by_facet),
                    pending=True,
                )
            rows.append(ImportRow(
                transaction_id=tx_id,
                date_iso=_date_iso(values.get("Date")),
                description=str(values.get("Description") or "")[:1000],
                income_minor=to_minor_units(values.get("Income")),
                expense_minor=to_minor_units(values.get("Expenses")),
                destination_sheet=proposal.destination_sheet[:80],
                suggestion=suggestion,
                abstention_reason=(proposal.abstention_reason or None) and proposal.abstention_reason[:300],
                decision=_assignment_decision(tx_id, assignment, duplicate.decision if duplicate else None),
                duplicate_candidate=bool(proposal.duplicate_candidate),
                duplicate_evidence=[part.strip()[:80] for part in duplicate.evidence.split(",") if part.strip()] if duplicate else [],
                duplicate_decision=duplicate.decision if duplicate else None,
                left_out=index in preview.left_out_indexes,
            ))
        return ImportPreview(
            preview_id=session.preview_id,
            expires_at=session.expires_at.isoformat(),
            rows=rows,
            issues=[_safe_issue(issue) for issue in preview.issues],
            source_fingerprint=preview.source_fingerprint,
            taxonomy_fingerprint=preview.taxonomy_fingerprint,
            can_apply=not blockers,
            blockers=blockers,
            new_entries=_entries_from_additions(preview.taxonomy_additions),
        )

    def _refresh_after_write(self) -> tuple[str, bool]:
        try:
            updated_snapshot = self.snapshot()
            refresh_from_snapshot(
                self.sqlite_path, updated_snapshot, self._snapshot_taxonomy_fingerprint(updated_snapshot),
            )
            self._rebuild_required = False
            return "current", False
        except Exception:
            self._rebuild_required = True
            return "rebuild_required", True

    def label_groups(self, *, status: str, q: str | None, page: int, page_size: int) -> LabelGroupPage:
        snapshot = self.snapshot()
        groups, unidentified = build_label_groups(snapshot)
        if status == "needs_review":
            groups = tuple(g for g in groups if g.status != "labeled")
        if q:
            needle = q.casefold()
            groups = tuple(g for g in groups if needle in g.sample_description.casefold())
        items = []
        for g in groups[(page - 1) * page_size: page * page_size]:
            hint, suggestion = g.suggestion, None
            if hint is not None:
                suggestion = Suggestion(
                    purpose_leaf_id=hint.purpose_leaf_id, flow_id=hint.flow_id, tag_ids=list(hint.tag_ids),
                    merchant_id=hint.merchant_id, assignment_method=hint.assignment_method,
                    confidence=hint.confidence, rationale=hint.rationale[:300],
                    support_by_facet=dict(hint.support_by_facet),
                    evaluation_by_facet=dict(hint.evaluation_by_facet), pending=True,
                )
            items.append(LabelGroupOut(
                group_key=g.group_key, sample_description=g.sample_description[:1000],
                transaction_ids=list(g.transaction_ids), count=g.count,
                income_minor=g.income_minor, expense_minor=g.expense_minor,
                first_date_iso=g.first_date_iso, last_date_iso=g.last_date_iso, status=g.status,
                purpose_leaf_id=g.purpose_leaf_id, flow_id=g.flow_id, merchant_id=g.merchant_id,
                tag_ids=list(g.tag_ids), mixed=g.mixed, suggestion=suggestion,
                abstention_reason=(g.abstention_reason or "")[:300] or None,
                bulk_labelable=g.bulk_labelable,
            ))
        return LabelGroupPage(
            items=items, page=page, page_size=page_size, total=len(groups),
            unidentified_count=unidentified, source_fingerprint=snapshot.fingerprint_sha256,
            taxonomy_fingerprint=self._snapshot_taxonomy_fingerprint(snapshot),
        )

    def submit_ledger_changes(self, request: LedgerChangeRequest) -> LedgerChangeResponse:
        change_set = LabelChangeSet(
            request.source_fingerprint, request.taxonomy_fingerprint,
            additions_from_entries(request.new_entries),
            tuple(LabelChange(c.transaction_id, c.purpose_leaf_id, c.flow_id, tuple(c.tag_ids), c.merchant_id)
                  for c in request.label_changes),
            field_edits=tuple(
                FieldEdit(e.transaction_id, date.fromisoformat(e.date_iso), e.description, e.income_minor, e.expense_minor)
                for e in request.field_edits
            ),
        )
        draft_ids = {e.id for e in request.new_entries}
        affected = len({c.transaction_id for c in request.label_changes} | {e.transaction_id for e in request.field_edits})
        applying = request.mode == "apply"
        if applying:
            # No _rebuild_required gate (unlike import apply): the full refresh after the write repairs the index.
            result = apply_label_changes(self.workbook_path, change_set, confirmed=True)
            issues, cache, applied = result.issues, "not_applicable", result.success
            if applied:
                cache, _ = self._refresh_after_write()
        else:
            issues, cache, applied = check_label_changes(self.workbook_path, change_set), "not_applicable", False
        out = [
            LedgerIssue(
                code=str(i.code)[:80],
                severity=i.severity if i.severity in {"info", "warning", "error"} else "error",
                message=_LEDGER_MESSAGES.get(i.code, _LEDGER_FALLBACK),
                entry_id=i.label_id if i.label_id in draft_ids else None,
            ) for i in issues
        ]
        blocking = [i for i in out if i.severity == "error"]
        if applying and not applied:
            codes = {i.code for i in out}
            code = next((c for c in ("stale_change", "workbook_locked", "unsupported_feature") if c in codes), None)
            if code is not None:
                raise ApiServiceError(409, code, _LEDGER_MESSAGES[code])
            raise ApiServiceError(409, "change_rejected", "These changes were not applied. Check them and try again.")
        return LedgerChangeResponse(
            applied=applied, can_apply=not blocking, affected_transaction_count=affected,
            new_entry_count=len(request.new_entries), issues=out, cache_status=cache,
        )

    def saved_terms(self) -> SavedTermList:
        snapshot = self.snapshot()
        return SavedTermList(
            items=[
                SavedTermOut(**asdict(term)) for term in list_saved_terms(snapshot)
                if term.dimension in ("purpose", "flow", "merchant", "tag")
            ],
            source_fingerprint=snapshot.fingerprint_sha256,
        )

    def delete_term(self, request: DeleteTermRequest) -> DeleteTermResponse:
        result = delete_saved_term(
            self.workbook_path, request.source_fingerprint, request.dimension, request.term_id,
            confirmed=request.confirmed,
        )
        if not result.success:
            code = next((issue.code for issue in result.issues if issue.code in _TERM_MESSAGES), None)
            if code is None:
                raise ApiServiceError(
                    409, "change_rejected", "Nothing was deleted. The workbook has a problem that needs fixing first.")
            raise ApiServiceError(404 if code == "term_not_found" else 409, code, _TERM_MESSAGES[code])
        cache, _ = self._refresh_after_write()
        return DeleteTermResponse(cache_status=cache)

    def apply(self, preview_id, request) -> ApplyResponse:
        session, snapshot = self._current_preview_session(
            preview_id, request.source_fingerprint, request.taxonomy_fingerprint,
        )
        if not self._is_can_apply(session.preview):
            raise ApiServiceError(409, "preview_incomplete", "Resolve every required row and duplicate decision before applying.")
        if self._rebuild_required:
            raise ApiServiceError(409, "cache_rebuild_required", "Refresh the local index before applying another import.")

        def apply_once(current: PreviewSession) -> ApplyResponse:
            result = apply_preview(self.workbook_path, current.preview, confirmed=True)
            if not result.success:
                codes = {issue.code for issue in result.issues}
                if "workbook_locked" in codes:
                    raise PreviewRejected("workbook_locked", WORKBOOK_LOCKED_MESSAGE)
                code = "stale_preview" if "stale_fingerprint" in codes or "stale_taxonomy_fingerprint" in codes else "apply_rejected"
                message = "The workbook or taxonomy changed; create a new preview." if code == "stale_preview" else "The preview failed final validation and was not applied."
                raise PreviewRejected(code, message)
            left_out = current.preview.left_out_indexes
            duplicate_decisions = {item.proposal_index: item.decision for item in current.preview.duplicate_candidates if item.proposal_index not in left_out}
            skipped_count = sum(value == "skip" for value in duplicate_decisions.values())
            included_count = len(current.preview.row_proposals) - skipped_count - len(left_out)
            cache, refresh_required = self._refresh_after_write()
            return ApplyResponse(
                workbook_applied=True, cache_status=cache, included_count=included_count,
                skipped_count=skipped_count, left_out_count=len(left_out), refresh_required=refresh_required,
            )

        try:
            return self.previews.apply(preview_id, apply_once)
        except PreviewRejected as exc:
            raise ApiServiceError(409, exc.code, exc.message) from exc
        except PreviewUnavailable as exc:
            raise ApiServiceError(409, "preview_consumed", "This preview has expired or has already had an apply attempt.") from exc

    def trends(self, category: str | None) -> TrendsResponse:
        rows = filter_transactions(self.snapshot(), category=category)
        return TrendsResponse(
            months=[MonthTrendResponse(**asdict(month)) for month in monthly_trends(rows)],
            unusual=[UnusualExpenseResponse(**asdict(item)) for item in unusual_expenses(rows)],
        )

    def monthly_analytics(
        self, period: str, food_root_id: str | None, flow_mapping: Mapping[str, str],
    ) -> MonthlyAnalytics:
        snapshot = self.snapshot()
        self._require_current_cache(snapshot)
        sql = query_monthly_sql(self.sqlite_path, period)
        food_ids = active_purpose_leaves_under(snapshot.taxonomy_nodes, food_root_id) if food_root_id else frozenset()
        if not food_ids:
            food = _suppressed_food_report(period, "Mapping required: choose an active Purpose root for Food.")
        else:
            try:
                food = build_food_share(snapshot, period=period, food_purpose_ids=food_ids, flow_mapping=flow_mapping)
            except Exception as exc:
                # Log the error type only: the message and payload can carry ledger amounts.
                logger.warning("Food share unavailable: %s", type(exc).__name__)
                food = None
        try:
            clusters = discover_clusters(snapshot, period=period, n_clusters=2)
            cluster_summary = ClusterSummary(
                provisional=True,
                cluster_count=len(clusters.aggregate_descriptors) if not clusters.suppressed_reason else 0,
                suppressed_reason=clusters.suppressed_reason,
            )
        except Exception as exc:
            logger.warning("Cluster analysis unavailable: %s", type(exc).__name__)
            cluster_summary = ClusterSummary(provisional=True, cluster_count=0, suppressed_reason="Cluster analysis is unavailable for this period.")
        return MonthlyAnalytics(
            period=period,
            income_minor=sql.income_minor,
            expense_minor=sql.expense_minor,
            transaction_count=sql.transaction_count,
            classified_count=sql.classified_count,
            unclassified_count=sql.unclassified_count,
            food_share=FoodShareResponse(
                gross_amount_share=food.gross_amount_share,
                gross_count_share=food.gross_count_share,
                classified_only_amount_share=food.classified_only_amount_share,
                purpose_coverage_count=food.purpose_coverage_count,
                purpose_coverage_amount=food.purpose_coverage_amount,
                suppressed_reason=food.suppressed_reason,
            ) if food is not None else None,
            clusters=cluster_summary,
        )