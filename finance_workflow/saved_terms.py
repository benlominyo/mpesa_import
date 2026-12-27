"""List the workbook's saved Purposes, Flows, Tags and Merchants, and delete one through the guarded writer."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from openpyxl import load_workbook

from .guarded_write import WORKBOOK_LOCKED_MESSAGE, guarded_workbook_write, replace_table_rows
from .label_changes import ALIAS_HEADERS, LABEL_HEADERS
from .models import ApplyResult, ValidationIssue, WorkbookSnapshot
from .operations import alias_matches_description, normalized_alias_pattern
from .taxonomy_additions import MERCHANT_HEADERS, TAXONOMY_HEADERS
from .workbook import is_workbook_locked, read_snapshot, workbook_fingerprint

_MESSAGES = {
    "confirmation_required": "The owner must confirm before the workbook is changed.",
    "stale_change": "The workbook changed after these terms were loaded.",
    "term_not_found": "This term is not in the workbook.",
    "term_has_children": "This Purpose has sub-categories. Delete those first.",
    "workbook_locked": WORKBOOK_LOCKED_MESSAGE,
    "unsupported_feature": "Macro-enabled workbooks are not supported.",
    "delete_round_trip_failed": "The delete did not survive temporary workbook validation.",
}


@dataclass(frozen=True)
class SavedTerm:
    term_id: str
    dimension: str
    name: str
    active: bool
    row_count: int
    has_children: bool


def _merchant_row_counts(snapshot: WorkbookSnapshot) -> Counter[str]:
    """Rows per Merchant, by the ledger's rule: the description matches that Merchant and no other."""
    counts: Counter[str] = Counter()
    descriptions = Counter(normalized_alias_pattern(row.description) for row in snapshot.transactions)
    for description, rows in descriptions.items():
        matches = {a.merchant_id for a in snapshot.merchant_aliases if alias_matches_description(a, description)}
        if len(matches) == 1:
            counts[matches.pop()] += rows
    return counts


def list_saved_terms(snapshot: WorkbookSnapshot) -> tuple[SavedTerm, ...]:
    """Every saved term, inactive ones included, by name."""
    # Keyed by kind too: a hand-edited sheet can use one ID for two kinds.
    nodes = {(node.dimension, node.label_id): node for node in snapshot.taxonomy_nodes}
    parents = {node.parent_id for node in snapshot.taxonomy_nodes}
    rows: dict[tuple[str, str], set[str]] = defaultdict(set)
    for label in snapshot.transaction_labels:
        rows[label.dimension, label.label_id].add(label.transaction_id)

    def path(dimension: str, label_id: str) -> str:
        names: list[str] = []
        seen: set[str] = set()
        cursor: str | None = label_id
        while (dimension, cursor) in nodes and cursor not in seen:
            seen.add(cursor)
            names.append(nodes[dimension, cursor].display_name)
            cursor = nodes[dimension, cursor].parent_id
        return " › ".join(reversed(names))

    merchant_rows = _merchant_row_counts(snapshot)
    terms = [
        SavedTerm(n.label_id, n.dimension, path(n.dimension, n.label_id), n.active,
                  len(rows[n.dimension, n.label_id]), n.label_id in parents)
        for n in snapshot.taxonomy_nodes
    ] + [
        SavedTerm(m.merchant_id, "merchant", m.display_name, m.active, merchant_rows[m.merchant_id], False)
        for m in snapshot.merchants
    ]
    return tuple(sorted(terms, key=lambda term: (term.name.casefold(), term.term_id)))


def _text(value: object) -> str:
    return str(value or "").strip()  # as the snapshot reader does


def delete_saved_term(
    workbook_path: Path, source_fingerprint: str, dimension: str, term_id: str, *, confirmed: bool,
) -> ApplyResult:
    """Delete one term, and what points to it: its row labels, or a Merchant's matching rules."""
    workbook_path = Path(workbook_path)

    def refuse(*codes: str) -> ApplyResult:
        issues = tuple(ValidationIssue(code, _MESSAGES[code]) for code in codes)
        return ApplyResult(False, "The term was not deleted", issues)

    if not confirmed:
        return refuse("confirmation_required")
    if not workbook_path.exists() or workbook_fingerprint(workbook_path) != source_fingerprint:
        return refuse("stale_change")
    if workbook_path.suffix.lower() == ".xlsm":
        return refuse("unsupported_feature")
    if is_workbook_locked(workbook_path):
        return refuse("workbook_locked")
    snapshot = read_snapshot(workbook_path)
    registry_errors = tuple(issue for issue in snapshot.issues if issue.severity == "error")
    if registry_errors:
        return ApplyResult(False, "The term was not deleted", registry_errors)
    term = next((t for t in list_saved_terms(snapshot) if (t.dimension, t.term_id) == (dimension, term_id)), None)
    if term is None:
        return refuse("term_not_found")
    if term.has_children:
        return refuse("term_has_children")

    is_merchant = dimension == "merchant"
    nodes, merchants = snapshot.taxonomy_nodes, snapshot.merchants
    aliases, labels = snapshot.merchant_aliases, snapshot.transaction_labels
    if is_merchant:
        merchants = tuple(m for m in merchants if m.merchant_id != term_id)
        aliases = tuple(a for a in aliases if a.merchant_id != term_id)
    else:
        nodes = tuple(n for n in nodes if (n.dimension, n.label_id) != (dimension, term_id))
        labels = tuple(l for l in labels if (l.dimension, l.label_id) != (dimension, term_id))

    def write(source: Path, temp: Path) -> None:
        workbook = load_workbook(source, data_only=False)
        try:
            if is_merchant:
                replace_table_rows(workbook, "Merchants", "MerchantsTable", MERCHANT_HEADERS,
                                   drop=lambda values: _text(values[0]) == term_id)
                if aliases != snapshot.merchant_aliases:
                    replace_table_rows(workbook, "Merchant Aliases", "MerchantAliasesTable", ALIAS_HEADERS,
                                       drop=lambda values: _text(values[1]) == term_id)
            else:
                replace_table_rows(
                    workbook, "Taxonomy", "TaxonomyTable", TAXONOMY_HEADERS,
                    drop=lambda values: (_text(values[1]).lower(), _text(values[0])) == (dimension, term_id),
                )
                if labels != snapshot.transaction_labels:
                    replace_table_rows(
                        workbook, "Transaction Labels", "TransactionLabelsTable", LABEL_HEADERS,
                        drop=lambda values: (_text(values[1]).lower(), _text(values[2])) == (dimension, term_id),
                    )
            workbook.save(temp)
        finally:
            workbook.close()

    def verify(post: WorkbookSnapshot) -> list[ValidationIssue]:
        kept = (post.taxonomy_nodes, post.merchants, post.merchant_aliases, post.transaction_labels)
        if kept == (nodes, merchants, aliases, labels) and post.transactions == snapshot.transactions:
            return []
        return [ValidationIssue("delete_round_trip_failed", _MESSAGES["delete_round_trip_failed"])]

    result = guarded_workbook_write(
        workbook_path, source_fingerprint, write=write, verify=verify,
        # The name stays out of the log: it can be a person or a shop.
        audit={"operation": "delete_term", "dimension": dimension, "cleared_row_count": term.row_count},
    )
    if [issue.code for issue in result.issues] == ["stale_fingerprint"]:
        return refuse("stale_change")
    return result
