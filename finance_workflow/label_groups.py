"""Read-only grouping of ledger rows by normalized description, with pending suggestions."""

from __future__ import annotations

import hashlib
from collections import defaultdict
from dataclasses import dataclass
from typing import Literal

from .classification import recommend_classification
from .models import ClassificationSuggestion, WorkbookSnapshot
from .operations import (
    alias_matches_description,
    fit_review_model,
    ledger_date_text,
    normalized_alias_pattern,
    row_suggestion,
)
from .sqlite_store import to_minor_units
from .taxonomy import ClassifierPolicy

_STATUS_ORDER = {"unlabeled": 0, "partial": 1, "labeled": 2}


@dataclass(frozen=True)
class LabelGroup:
    group_key: str
    sample_description: str
    transaction_ids: tuple[str, ...]
    count: int
    income_minor: int
    expense_minor: int
    first_date_iso: str
    last_date_iso: str
    status: Literal["unlabeled", "partial", "labeled"]
    purpose_leaf_id: str | None
    flow_id: str | None
    merchant_id: str | None
    tag_ids: tuple[str, ...]
    mixed: bool
    suggestion: ClassificationSuggestion | None
    abstention_reason: str | None
    # False for the group of rows with no usable description: it is listed, never labelled as one group.
    bulk_labelable: bool


@dataclass(frozen=True)
class _Pending:
    norm: str
    rows: list
    status: Literal["unlabeled", "partial", "labeled"]
    purpose: str | None
    flow: str | None
    tags: tuple[str, ...]
    mixed: bool
    merchant: str | None


def build_label_groups(
    snapshot: WorkbookSnapshot, *, include_suggestions: bool = True,
) -> tuple[tuple[LabelGroup, ...], int]:
    approved: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for label in snapshot.transaction_labels:
        if label.review_status == "owner-approved":
            approved[label.transaction_id][label.dimension].append(label.label_id)

    rows_by_norm: dict[str, list] = {}
    skipped = 0
    for row in snapshot.transactions:
        if not row.transaction_id:
            skipped += 1
            continue
        rows_by_norm.setdefault(normalized_alias_pattern(row.description), []).append(row)

    def uniform(rows, dimension):
        found = [approved[r.transaction_id][dimension] for r in rows]
        if all(len(ids) == 1 for ids in found) and len({ids[0] for ids in found}) == 1:
            return found[0][0]
        return None

    pending: list[_Pending] = []
    for norm, rows in rows_by_norm.items():
        purposes = [approved[r.transaction_id]["purpose"] for r in rows]
        with_purpose = sum(1 for ids in purposes if ids)
        status = "labeled" if with_purpose == len(rows) else "partial" if with_purpose else "unlabeled"
        tag_sets = [set(approved[r.transaction_id]["tag"]) for r in rows]
        merchants = {a.merchant_id for a in snapshot.merchant_aliases if alias_matches_description(a, norm)}
        pending.append(_Pending(
            norm, rows, status, uniform(rows, "purpose"), uniform(rows, "flow"),
            tuple(sorted(set.intersection(*tag_sets))),
            len({i for ids in purposes for i in ids}) > 1,
            next(iter(merchants)) if len(merchants) == 1 else None,
        ))

    # Fit at most once, and only when some group will actually be suggested for.
    model = None
    if include_suggestions and any(p.status != "labeled" for p in pending):
        model = fit_review_model(snapshot)
    policy = ClassifierPolicy()

    groups = []
    for p in pending:
        norm, rows, status = p.norm, p.rows, p.status
        sample = rows[0].description if norm and isinstance(rows[0].description, str) else ""
        suggestion = reason = None
        if include_suggestions and status != "labeled":
            suggestion, reason = row_suggestion(recommend_classification(
                sample, taxonomy=snapshot.taxonomy_nodes, aliases=snapshot.merchant_aliases,
                model=model, policy=policy,
            ), model)
        dates = [d for d in (ledger_date_text(r.date) for r in rows) if d]
        groups.append(LabelGroup(
            group_key=hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16],
            sample_description=sample,
            transaction_ids=tuple(r.transaction_id for r in rows),
            count=len(rows),
            income_minor=sum(to_minor_units(r.income) or 0 for r in rows),
            expense_minor=sum(to_minor_units(r.expenses) or 0 for r in rows),
            first_date_iso=min(dates, default=""),
            last_date_iso=max(dates, default=""),
            status=status, purpose_leaf_id=p.purpose, flow_id=p.flow, merchant_id=p.merchant,
            tag_ids=p.tags, mixed=p.mixed, suggestion=suggestion, abstention_reason=reason,
            bulk_labelable=bool(norm),
        ))
    groups.sort(key=lambda g: (_STATUS_ORDER[g.status], -g.count, g.sample_description.casefold()))
    return tuple(groups), skipped
