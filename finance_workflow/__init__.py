"""Shared local finance workflow package."""

from .categories import CategoryRule, CategorySuggestion, suggest_category
from .classification import EvaluationReport, ModelBundle, build_reviewed_dataset, evaluate_local_classifiers, fit_local_classifiers, recommend_classification
from .labels import approve_classification, classify_with_approved_rules, validate_transaction_labels
from .migration import build_migration_candidate, preview_migration
from .models import (
    ApplyResult,
    ChangePreview,
    DuplicateCandidate,
    LedgerEdit,
    ImportDecision,
    LedgerTransaction,
    MigrationDecision,
    MigrationGroup,
    MigrationPreview,
    MigrationResult,
    ParsedTransaction,
    RowProposal,
    StatementParseResult,
    ValidationIssue,
    WorkbookSchema,
    WorkbookSnapshot,
)
from .operations import apply_preview, preview_edits, preview_import, resolve_import_decisions
from .schema import inspect_schema
from .statement import parse_statement
from .workbook import read_snapshot

__all__ = [
    "ApplyResult",
    "CategoryRule",
    "CategorySuggestion",
    "ChangePreview",
    "DuplicateCandidate",
    "EvaluationReport",
    "ModelBundle",
    "LedgerEdit",
    "ImportDecision",
    "LedgerTransaction",
    "MigrationDecision",
    "MigrationGroup",
    "MigrationPreview",
    "MigrationResult",
    "ParsedTransaction",
    "RowProposal",
    "StatementParseResult",
    "ValidationIssue",
    "WorkbookSchema",
    "WorkbookSnapshot",
    "approve_classification",
    "apply_preview",
    "build_migration_candidate",
    "classify_with_approved_rules",
    "evaluate_local_classifiers",
    "fit_local_classifiers",
    "inspect_schema",
    "parse_statement",
    "preview_edits",
    "preview_import",
    "preview_migration",
    "read_snapshot",
    "recommend_classification",
    "resolve_import_decisions",
    "suggest_category",
    "validate_transaction_labels",
    "build_reviewed_dataset",
]
