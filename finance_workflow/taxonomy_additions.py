"""Owner-created taxonomy and merchant drafts: validation and guarded-write helpers."""

from __future__ import annotations

from dataclasses import dataclass
import re

from openpyxl import Workbook

from .guarded_write import append_table_rows
from .models import ValidationIssue, WorkbookSnapshot
from .taxonomy import Merchant, TaxonomyNode

NEW_ENTRY_ID = re.compile(r"(purpose|flow|tag|merchant)-[0-9a-f]{32}\Z")
MAX_NEW_ENTRIES = 200
TAXONOMY_HEADERS = ("Label ID", "Dimension", "Display Name", "Parent ID", "Active")
MERCHANT_HEADERS = ("Merchant ID", "Display Name", "Active")

_MESSAGES = {
    "invalid_new_id": "New entry ID is not valid for its dimension.",
    "id_exists": "New entry ID already exists or is repeated.",
    "invalid_name": "New entry name is not valid.",
    "duplicate_name": "A matching entry already exists.",
    "unknown_parent": "New entry parent is not an available Purpose.",
    "hierarchy_not_allowed": "This kind of entry cannot have a parent.",
    "parent_has_labels": "The parent Purpose already has labelled transactions.",
    "too_many_new_entries": "Too many new entries in one request.",
    "taxonomy_round_trip_failed": "New entries were not read back as written.",
}


@dataclass(frozen=True)
class TaxonomyAdditions:
    nodes: tuple[TaxonomyNode, ...] = ()
    merchants: tuple[Merchant, ...] = ()


def _issue(code: str, label_id: str | None = None) -> ValidationIssue:
    return ValidationIssue(code, _MESSAGES[code], label_id=label_id)


def _name_ok(name: str) -> bool:
    n = name.strip()
    return (
        1 <= len(n) <= 120
        and not any(ord(c) < 32 or ord(c) == 127 or 0x80 <= ord(c) < 0xA0 for c in n)
        and n[0] not in "=+-@"
    )


def _key(dimension: str, parent: str | None, name: str) -> tuple:
    return (dimension, parent, name.strip().casefold())


def _draft_chain_ok(start: str, draft_parent: dict[str, str | None], active: set[str]) -> bool:
    """True if the parent chain from a draft ends at an active Purpose (or a root draft) with no loop."""
    cursor, visited = draft_parent[start], {start}
    while cursor is not None and cursor not in active:
        if cursor in visited or cursor not in draft_parent:
            return False
        visited.add(cursor)
        cursor = draft_parent[cursor]
    return True


def validate_additions(
    additions: TaxonomyAdditions, snapshot: WorkbookSnapshot
) -> tuple[ValidationIssue, ...]:
    drafts = [(n.label_id, n.dimension, n.display_name, n.parent_id) for n in additions.nodes]
    drafts += [(m.merchant_id, "merchant", m.display_name, None) for m in additions.merchants]
    if len(drafts) > MAX_NEW_ENTRIES:
        return (_issue("too_many_new_entries"),)

    issues: list[ValidationIssue] = []
    seen_ids = {n.label_id for n in snapshot.taxonomy_nodes} | {
        m.merchant_id for m in snapshot.merchants
    }
    seen_names = {_key(n.dimension, n.parent_id, n.display_name) for n in snapshot.taxonomy_nodes}
    seen_names |= {_key("merchant", None, m.display_name) for m in snapshot.merchants}
    active_purposes = {
        n.label_id for n in snapshot.taxonomy_nodes if n.dimension == "purpose" and n.active
    }
    labelled = {label.label_id for label in snapshot.transaction_labels if label.dimension == "purpose"}
    draft_parent = {i: p for i, d, _, p in drafts if d == "purpose"}

    for draft_id, dimension, name, parent in drafts:
        match = NEW_ENTRY_ID.match(draft_id)
        if not match or match.group(1) != dimension:
            issues.append(_issue("invalid_new_id", draft_id))
        elif draft_id in seen_ids:
            issues.append(_issue("id_exists", draft_id))
        seen_ids.add(draft_id)

        if not _name_ok(name):
            issues.append(_issue("invalid_name", draft_id))
        else:
            key = _key(dimension, parent, name)
            if key in seen_names:
                issues.append(_issue("duplicate_name", draft_id))
            seen_names.add(key)

        if parent is None:
            continue
        if dimension != "purpose":
            issues.append(_issue("hierarchy_not_allowed", draft_id))
            continue
        if parent in active_purposes:
            if parent in labelled:
                issues.append(_issue("parent_has_labels", draft_id))
        elif not _draft_chain_ok(draft_id, draft_parent, active_purposes):
            issues.append(_issue("unknown_parent", draft_id))
    return tuple(issues)


def merged_registries(
    snapshot: WorkbookSnapshot, additions: TaxonomyAdditions
) -> tuple[tuple[TaxonomyNode, ...], tuple[Merchant, ...]]:
    return (
        snapshot.taxonomy_nodes + additions.nodes,
        snapshot.merchants + additions.merchants,
    )


def write_additions(workbook: Workbook, additions: TaxonomyAdditions) -> None:
    """Append the drafts to the Taxonomy and Merchants tables; callers must run validate_additions first."""
    append_table_rows(
        workbook, "Taxonomy", "TaxonomyTable", TAXONOMY_HEADERS,
        [
            {"Label ID": n.label_id, "Dimension": n.dimension,
             "Display Name": n.display_name.strip(), "Parent ID": n.parent_id, "Active": True}
            for n in additions.nodes
        ],
    )
    append_table_rows(
        workbook, "Merchants", "MerchantsTable", MERCHANT_HEADERS,
        [
            {"Merchant ID": m.merchant_id, "Display Name": m.display_name.strip(), "Active": True}
            for m in additions.merchants
        ],
    )


def additions_round_trip_issues(
    additions: TaxonomyAdditions, post: WorkbookSnapshot
) -> list[ValidationIssue]:
    nodes = {n.label_id: n for n in post.taxonomy_nodes}
    merchants = {m.merchant_id: m for m in post.merchants}
    issues = []
    for n in additions.nodes:
        got = nodes.get(n.label_id)
        if got is None or (got.dimension, got.display_name, got.parent_id, got.active) != (
            n.dimension, n.display_name.strip(), n.parent_id, True
        ):
            issues.append(_issue("taxonomy_round_trip_failed", n.label_id))
    for m in additions.merchants:
        got = merchants.get(m.merchant_id)
        if got is None or (got.display_name, got.active) != (m.display_name.strip(), True):
            issues.append(_issue("taxonomy_round_trip_failed", m.merchant_id))
    return issues
