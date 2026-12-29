"""Pydantic v1 request and response models for API contract v1."""

from __future__ import annotations

from datetime import date
from typing import Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, StrictBool, StrictInt, confloat, conint, constr, validator


class ApiModel(BaseModel):
    class Config:
        extra = "forbid"


class ApiError(ApiModel):
    code: constr(min_length=1, max_length=80)
    message: constr(min_length=1, max_length=300)


class HealthResponse(ApiModel):
    status: Literal["ok"]
    api_version: str
    workbook_loaded: bool


class WorkbookStatus(ApiModel):
    ready: bool
    fingerprint: Optional[str] = Field(...)
    taxonomy_fingerprint: Optional[str] = Field(...)
    transaction_count: conint(ge=0)
    cache_status: Literal["current", "stale", "missing", "rebuild_required"]


class RefreshResponse(ApiModel):
    cache_status: Literal["current"]
    fingerprint: str
    taxonomy_fingerprint: str
    transaction_count: conint(ge=0)


class TransactionRow(ApiModel):
    transaction_id: constr(min_length=1, max_length=128)
    period: constr(regex=r"^[0-9]{4}-(0[1-9]|1[0-2])$")
    date_iso: str
    description: constr(max_length=1000)
    income_minor: Optional[StrictInt] = Field(...)
    expense_minor: Optional[StrictInt] = Field(...)
    purpose_path: Optional[str] = Field(...)
    flow: Optional[str] = Field(...)
    merchant: Optional[str] = Field(...)
    tag_names: List[str]
    review_status: Literal["pending", "owner-approved"]
    assignment_method: Optional[Literal["manual", "approved_rule", "model", "legacy"]] = Field(...)
    exception_reason: constr(max_length=300)


class TransactionPage(ApiModel):
    items: List[TransactionRow]
    page: conint(ge=1)
    page_size: conint(ge=1, le=100)
    total: conint(ge=0)


class TaxonomyNodeResponse(ApiModel):
    label_id: constr(min_length=1, max_length=128)
    display_name: constr(min_length=1, max_length=120)
    parent_id: Optional[str] = Field(...)
    active: bool
    children: List["TaxonomyNodeResponse"] = Field(...)


TaxonomyNodeResponse.update_forward_refs()


class Choice(ApiModel):
    id: constr(min_length=1, max_length=128)
    display_name: constr(min_length=1, max_length=120)


class TaxonomyResponse(ApiModel):
    purpose_tree: List[TaxonomyNodeResponse]
    flow_choices: List[Choice]
    tag_choices: List[Choice]
    merchant_choices: List[Choice]
    taxonomy_fingerprint: str


class SavedTermOut(ApiModel):
    term_id: str
    dimension: Literal["purpose", "flow", "merchant", "tag"]
    name: str
    active: bool
    row_count: conint(ge=0)
    has_children: bool


class SavedTermList(ApiModel):
    items: List[SavedTermOut]
    source_fingerprint: str


class DeleteTermRequest(ApiModel):
    confirmed: Literal[True]
    source_fingerprint: constr(min_length=1, max_length=128)
    dimension: Literal["purpose", "flow", "merchant", "tag"]
    term_id: constr(min_length=1, max_length=128)


class DeleteTermResponse(ApiModel):
    cache_status: Literal["current", "rebuild_required"]


class Suggestion(ApiModel):
    purpose_leaf_id: Optional[str] = Field(...)
    flow_id: Optional[str] = Field(...)
    tag_ids: List[str]
    merchant_id: Optional[str] = Field(...)
    assignment_method: Literal["approved_rule", "model"]
    confidence: Optional[confloat(ge=0, le=1)] = Field(...)
    rationale: constr(max_length=300)
    support_by_facet: Dict[str, conint(ge=0)]
    evaluation_by_facet: Dict[str, confloat(ge=0, le=1)]
    pending: Literal[True]


class AssignmentDecision(ApiModel):
    transaction_id: constr(min_length=1, max_length=128)
    purpose_leaf_id: Optional[constr(max_length=128)] = Field(...)
    flow_id: Optional[constr(max_length=128)] = Field(...)
    tag_ids: List[constr(max_length=128)]
    merchant_id: Optional[constr(max_length=128)] = Field(...)
    owner_approved: StrictBool
    duplicate_decision: Optional[Literal["import", "skip"]] = Field(...)
    left_out: StrictBool = False


class NewEntry(ApiModel):
    id: constr(regex=r"^(purpose|flow|tag|merchant)-[0-9a-f]{32}$")
    dimension: Literal["purpose", "flow", "tag", "merchant"]
    display_name: constr(min_length=1, max_length=120)
    parent_id: Optional[constr(max_length=128)] = Field(...)


class ImportRow(ApiModel):
    transaction_id: constr(min_length=1, max_length=128)
    date_iso: str
    description: constr(max_length=1000)
    income_minor: Optional[StrictInt] = Field(...)
    expense_minor: Optional[StrictInt] = Field(...)
    destination_sheet: constr(max_length=80)
    suggestion: Optional[Suggestion] = Field(...)
    abstention_reason: Optional[constr(max_length=300)] = Field(...)
    decision: Optional[AssignmentDecision] = Field(...)
    duplicate_candidate: bool
    duplicate_evidence: List[constr(max_length=80)]
    duplicate_decision: Optional[Literal["import", "skip"]] = Field(...)
    left_out: bool


class PreviewIssue(ApiModel):
    code: constr(max_length=80)
    severity: Literal["info", "warning", "error"]
    message: constr(max_length=300)


class PreviewBlocker(ApiModel):
    transaction_id: Optional[constr(min_length=1, max_length=128)] = Field(...)
    code: Literal["no_rows", "duplicate_undecided", "not_approved", "nothing_to_import", "error_issue"]
    message: constr(max_length=300)


class ImportPreview(ApiModel):
    preview_id: UUID
    expires_at: str
    rows: List[ImportRow]
    issues: List[PreviewIssue]
    source_fingerprint: str
    taxonomy_fingerprint: str
    can_apply: bool
    blockers: List[PreviewBlocker]
    new_entries: List[NewEntry]


class DecisionRequest(ApiModel):
    source_fingerprint: constr(min_length=1, max_length=128)
    taxonomy_fingerprint: constr(min_length=1, max_length=128)
    decisions: List[AssignmentDecision] = Field(max_items=5000)
    new_entries: List[NewEntry] = Field(default_factory=list, max_items=200)


class ApplyRequest(ApiModel):
    confirmed: Literal[True]
    source_fingerprint: constr(min_length=1, max_length=128)
    taxonomy_fingerprint: constr(min_length=1, max_length=128)


class ApplyResponse(ApiModel):
    workbook_applied: bool
    cache_status: Literal["current", "rebuild_required", "not_applicable"]
    included_count: conint(ge=0)
    skipped_count: conint(ge=0)
    left_out_count: conint(ge=0)
    refresh_required: bool


class LabelGroupOut(ApiModel):
    group_key: constr(min_length=1, max_length=64)
    sample_description: constr(max_length=1000)
    transaction_ids: List[constr(min_length=1, max_length=128)]
    count: conint(ge=0)
    income_minor: StrictInt
    expense_minor: StrictInt
    first_date_iso: str
    last_date_iso: str
    status: Literal["unlabeled", "partial", "labeled"]
    purpose_leaf_id: Optional[str] = Field(...)
    flow_id: Optional[str] = Field(...)
    merchant_id: Optional[str] = Field(...)
    tag_ids: List[str]
    mixed: bool
    suggestion: Optional[Suggestion] = Field(...)
    abstention_reason: Optional[constr(max_length=300)] = Field(...)
    bulk_labelable: bool


class LabelGroupPage(ApiModel):
    items: List[LabelGroupOut]
    page: conint(ge=1)
    page_size: conint(ge=1, le=100)
    total: conint(ge=0)
    unidentified_count: conint(ge=0)
    source_fingerprint: str
    taxonomy_fingerprint: str


class LabelChangeIn(ApiModel):
    transaction_id: constr(min_length=1, max_length=128)
    purpose_leaf_id: constr(min_length=1, max_length=128)
    flow_id: Optional[constr(max_length=128)] = Field(...)
    tag_ids: List[constr(max_length=128)]
    merchant_id: Optional[constr(max_length=128)] = Field(...)


class FieldEditIn(ApiModel):
    transaction_id: constr(min_length=1, max_length=128)
    date_iso: constr(regex=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    description: constr(min_length=1, max_length=1000)
    income_minor: Optional[conint(ge=0, le=10**12, strict=True)] = Field(...)
    expense_minor: Optional[conint(ge=0, le=10**12, strict=True)] = Field(...)

    @validator("date_iso")
    def _real_date(cls, value: str) -> str:
        date.fromisoformat(value)  # 2026-02-30 raises, which the app reports as invalid_request
        return value


class LedgerChangeRequest(ApiModel):
    mode: Literal["check", "apply"]
    source_fingerprint: constr(min_length=1, max_length=128)
    taxonomy_fingerprint: constr(min_length=1, max_length=128)
    new_entries: List[NewEntry] = Field(max_items=200)
    label_changes: List[LabelChangeIn] = Field(max_items=5000)
    field_edits: List[FieldEditIn] = Field(default_factory=list, max_items=5000)


class LedgerIssue(ApiModel):
    code: constr(max_length=80)
    severity: Literal["info", "warning", "error"]
    message: constr(max_length=300)
    transaction_id: Optional[constr(max_length=128)] = None
    entry_id: Optional[constr(max_length=128)] = None


class LedgerChangeResponse(ApiModel):
    applied: bool
    can_apply: bool
    affected_transaction_count: conint(ge=0)
    new_entry_count: conint(ge=0)
    issues: List[LedgerIssue]
    cache_status: Literal["current", "rebuild_required", "not_applicable"]


class FoodShareResponse(ApiModel):
    gross_amount_share: Optional[confloat(ge=0, le=1)] = Field(...)
    gross_count_share: Optional[confloat(ge=0, le=1)] = Field(...)
    classified_only_amount_share: Optional[confloat(ge=0, le=1)] = Field(...)
    purpose_coverage_count: confloat(ge=0, le=1)
    purpose_coverage_amount: confloat(ge=0, le=1)
    suppressed_reason: Optional[constr(max_length=240)] = Field(...)


class ClusterSummary(ApiModel):
    provisional: Literal[True]
    cluster_count: conint(ge=0)
    suppressed_reason: Optional[constr(max_length=240)] = Field(...)


class MonthlyAnalytics(ApiModel):
    period: constr(regex=r"^[0-9]{4}-(0[1-9]|1[0-2])$")
    income_minor: StrictInt
    expense_minor: StrictInt
    transaction_count: conint(ge=0)
    classified_count: conint(ge=0)
    unclassified_count: conint(ge=0)
    food_share: Optional[FoodShareResponse] = Field(...)
    clusters: ClusterSummary


class MonthTrendResponse(ApiModel):
    period: constr(regex=r"^[0-9]{4}-(0[1-9]|1[0-2])$")
    income_minor: StrictInt
    expense_minor: StrictInt
    net_minor: StrictInt
    savings_rate: Optional[float] = Field(...)
    expense_3mo_avg_minor: Optional[StrictInt] = Field(...)
    expense_mom_change_minor: Optional[StrictInt] = Field(...)


class UnusualExpenseResponse(ApiModel):
    period: constr(regex=r"^[0-9]{4}-(0[1-9]|1[0-2])$")
    source_sheet: str
    source_row: conint(ge=1)
    description: str
    expense_minor: StrictInt
    robust_z: float


class TrendsResponse(ApiModel):
    months: List[MonthTrendResponse]
    unusual: List[UnusualExpenseResponse]
