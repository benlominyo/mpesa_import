"""Typed records shared by the local finance workflow."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import TYPE_CHECKING, Literal, Mapping, Sequence

if TYPE_CHECKING:
    from .taxonomy_additions import TaxonomyAdditions
    from .taxonomy import Merchant, MerchantAlias, TaxonomyNode, TransactionLabel


@dataclass(frozen=True)
class LedgerTransaction:
    """One source-traceable transaction row from a ledger workbook."""

    month: str | None
    date: date | datetime | str | None
    description: str
    category: str | None
    income: float | None
    expenses: float | None
    balance: float | None
    source_sheet: str
    source_row: int
    period: str | None = None
    transaction_id: str | None = None
    receipt_number: str | None = None


@dataclass(frozen=True)
class ValidationIssue:
    """A structured, reviewable workbook or input issue."""

    code: str
    message: str
    severity: str = "error"
    sheet: str | None = None
    coordinate: str | None = None
    label_id: str | None = None


@dataclass(frozen=True)
class WorkbookSnapshot:
    """A read-only view of ledger rows and a workbook fingerprint."""

    path: str
    fingerprint_sha256: str
    month_sheets: tuple[str, ...] = ()
    transactions: tuple[LedgerTransaction, ...] = ()
    category_choices: tuple[str, ...] = ()
    formula_managed_cells: tuple[str, ...] = ()
    taxonomy_nodes: tuple[TaxonomyNode, ...] = ()
    merchants: tuple[Merchant, ...] = ()
    merchant_aliases: tuple[MerchantAlias, ...] = ()
    transaction_labels: tuple[TransactionLabel, ...] = ()
    issues: tuple[ValidationIssue, ...] = ()


@dataclass(frozen=True)
class MoneyPulsePeriod:
    """Aggregated totals for one completed calendar month."""

    period: str
    income_total: float
    expense_total: float
    net_total: float
    expense_totals_by_category: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class MoneyPulseReport:
    """Privacy-minimized monthly aggregates and data-quality counts."""

    periods: tuple[MoneyPulsePeriod, ...]
    issue_counts: Mapping[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class WorkbookSchema:
    """Characterized structure of a supported ledger workbook."""

    path: str
    month_sheets: tuple[str, ...] = ()
    required_columns: Mapping[str, int] = field(default_factory=dict)
    header_rows: Mapping[str, int] = field(default_factory=dict)
    category_choices: tuple[str, ...] = ()
    category_validation_sources: tuple[str, ...] = ()
    formula_managed_cells: tuple[str, ...] = ()
    supported_features: tuple[str, ...] = ()
    table_ranges: Mapping[str, str] = field(default_factory=dict)
    taxonomy_nodes: tuple[TaxonomyNode, ...] = ()
    merchants: tuple[Merchant, ...] = ()
    merchant_aliases: tuple[MerchantAlias, ...] = ()
    transaction_labels: tuple[TransactionLabel, ...] = ()
    issues: tuple[ValidationIssue, ...] = ()


@dataclass(frozen=True)
class MigrationGroup:
    normalized_key: str
    transaction_ids: tuple[str, ...]
    legacy_label_counts: Mapping[str, int] = field(default_factory=dict)
    needs_row_review: bool = False


@dataclass(frozen=True)
class MigrationPreview:
    source_fingerprint: str
    groups: tuple[MigrationGroup, ...] = ()
    source_row_count: int = 0
    income_total: float = 0.0
    expense_total: float = 0.0
    issues: tuple[ValidationIssue, ...] = ()


@dataclass(frozen=True)
class MigrationDecision:
    transaction_id: str
    flow_id: str | None = None
    purpose_leaf_id: str | None = None
    tag_ids: tuple[str, ...] = ()
    merchant_id: str | None = None
    merchant_alias_id: str | None = None
    owner_approved: bool = False


@dataclass(frozen=True)
class MigrationResult:
    candidate_path: str
    source_fingerprint: str
    candidate_fingerprint: str
    source_row_count: int
    candidate_row_count: int
    income_total: float
    expense_total: float
    issues: tuple[ValidationIssue, ...] = ()


@dataclass(frozen=True)
class FoodShareReport:
    period: str
    gross_purchase_amount: float
    gross_purchase_count: int
    food_numerator_amount: float
    food_numerator_count: int
    gross_amount_share: float | None
    gross_count_share: float | None
    classified_only_amount_share: float | None
    purpose_coverage_amount: float
    purpose_coverage_count: float
    excluded_income_amount: float
    excluded_transfer_amount: float
    excluded_refund_amount: float
    suppressed_reason: str | None = None


@dataclass(frozen=True)
class ClusterReport:
    period: str
    chosen_cluster_count: int
    stability: float | None
    quality: float | None
    aggregate_descriptors: tuple[Mapping[str, object], ...] = ()
    provisional: bool = True
    suppressed_reason: str | None = None
    random_state: int = 42
    feature_mode: str = "text_merchant"
    source_fingerprint: str | None = None


@dataclass(frozen=True)
class ParsedTransaction:
    """A normalized, receipt-traceable transaction from a statement."""

    timestamp: datetime
    description: str
    status: str
    paid_in: float | None = None
    withdrawn: float | None = None
    balance: float | None = None
    receipt_number: str | None = None


@dataclass(frozen=True)
class StatementParseResult:
    """Fail-closed statement parse result with structured issues."""

    accepted_transactions: tuple[ParsedTransaction, ...] = ()
    excluded_status_counts: Mapping[str, int] = field(default_factory=dict)
    issues: tuple[ValidationIssue, ...] = ()


@dataclass(frozen=True)
class LedgerEdit:
    """A transaction edit restricted to the source sheet and source row."""

    source_sheet: str
    source_row: int
    changes: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class ImportDecision:
    """One explicit owner correction or acceptance staged to an import proposal."""

    transaction_id: str | None = None
    proposal_index: int | None = None
    flow_id: str | None = None
    purpose_leaf_id: str | None = None
    tag_ids: tuple[str, ...] = ()
    merchant_id: str | None = None
    owner_approved: bool = False
    duplicate_decision: str | None = None
    # Left out of this apply; the row is not written and comes back on the next preview.
    left_out: bool = False


@dataclass(frozen=True)
class ClassificationSuggestion:
    """A pending rule or model hint for one import row. Never an owner decision."""

    purpose_leaf_id: str | None
    flow_id: str | None
    tag_ids: tuple[str, ...]
    merchant_id: str | None
    assignment_method: Literal["approved_rule", "model"]
    confidence: float | None
    rationale: str
    support_by_facet: Mapping[str, int] = field(default_factory=dict)
    evaluation_by_facet: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class RowProposal:
    """One proposed ledger row change with source traceability."""

    destination_sheet: str
    destination_row: int
    before: Mapping[str, object] = field(default_factory=dict)
    after: Mapping[str, object] = field(default_factory=dict)
    category_rationale: str = ""
    duplicate_candidate: bool = False
    approved: bool | None = None
    # Owner-approved assignment only; set by resolve_import_decisions.
    classification: object | None = None
    suggestion: ClassificationSuggestion | None = None
    abstention_reason: str | None = None


@dataclass(frozen=True)
class DuplicateCandidate:
    """Evidence for a possible duplicate transaction."""

    receipt_number: str | None
    evidence: str
    proposal_index: int
    decision: str | None = None


@dataclass(frozen=True)
class ChangePreview:
    """A read-only preview that can become applicable only after review."""

    source_fingerprint: str
    row_proposals: tuple[RowProposal, ...] = ()
    duplicate_candidates: tuple[DuplicateCandidate, ...] = ()
    issues: tuple[ValidationIssue, ...] = ()
    taxonomy_fingerprint: str = ""
    # None means no additions; consumers use `preview.taxonomy_additions or TaxonomyAdditions()`.
    taxonomy_additions: "TaxonomyAdditions | None" = None
    # Proposal indexes the owner left out of this apply: not written, no decision needed.
    left_out_indexes: frozenset[int] = frozenset()


@dataclass(frozen=True)
class ApplyResult:
    """Result of a guarded workbook write attempt."""

    success: bool
    message: str
    issues: tuple[ValidationIssue, ...] = ()
    backup_path: str | None = None
