# Hierarchical Ledger Categorization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the flat one-cell category workflow with a locally supervised, owner-approved classification system that supports a hierarchical purpose, independent tags, merchant identity, safe future-import preassignment, R/Shiny review, Excel maintenance, and transparent monthly analysis.

**Architecture:** The shared Python package remains the sole workbook reader/writer and owns taxonomy validation, migration, classification, import gating, and analytics. Pandas handles typed row/training/report data; openpyxl makes controlled workbook edits; scikit-learn supplies an in-memory local text baseline; NumPy supports numeric analysis; Matplotlib renders local exploratory diagnostics. R/Shiny uses the existing reticulate bridge and exposes taxonomy browsing, grouped/row exception review, and analytics. Excel stores the same taxonomy, aliases, and transaction-label links in readable tables, with stable transaction IDs and a refreshable monthly summary.

**Tech Stack:** Python 3.10+, pandas, NumPy, scikit-learn, Matplotlib, openpyxl, pytest; R Shiny, reticulate, testthat.

**Spec:** [Hierarchical, Multi-Label Ledger Categorization Design](../specs/2026-12-19-hierarchical-ledger-categorization-design.md)

## Global Constraints

- Python remains the only programmatic workbook reader/writer; use openpyxl for workbook edits and pandas for typed normalization, training-set assembly, grouping, and reporting. Do not use `pandas.to_excel` to rewrite a finance workbook.
- Keep transaction processing and model fitting local; do not call hosted models/embeddings, add telemetry, download model/data assets at runtime, persist fitted models/text vocabularies by default, or log real descriptions, amounts, merchants, receipts, or row-level financial records.
- Use only explicitly selected active-workbook rows whose labels have explicit `owner-approved` state as training evidence. Suggestions, pending Excel edits, migration guesses, clusters, statement preview rows, backups, and synthetic fixtures are not training examples.
- The source workbook is never migrated in place. Migration writes a separate candidate, reconciles row counts and income/expense totals, and leaves active-workbook selection to the owner.
- A purpose leaf is required before a new import row can be applied; tags are zero or more independent assignments; Flow is separate from Purpose; merchant identity alone never implies one purpose.
- Only one unambiguous owner-approved alias/rule may preassign covered facets. Model preassignment is disabled by default and remains suggestion-only until grouped temporal evaluation passes a policy explicitly approved by the owner.
- K-means clusters are provisional discovery aids. They never become taxonomy labels or influence import decisions. Food shares are computed from approved Purpose/Flow assignments, not clusters.
- Preserve preview → explicit owner review/confirmation → source fingerprint check → writer lock → backup → temporary workbook validation → atomic replacement for every programmatic write. Excel must be closed before app/CLI writes.
- Bind staged review decisions to the workbook fingerprint and taxonomy version; edits to either require a fresh preview. Invalid, inactive, ambiguous, or unknown taxonomy IDs fail closed to pending/review.
- Before editing any already-modified README/quickstart/cheatsheet file, inspect its current diff and preserve unrelated user edits; stage only the specific intended hunks.
- Keep the R app bound to `127.0.0.1`; do not create a second R or pandas workbook writer. Keep duplicate matching deterministic and separate from ML; a skipped duplicate must not enter the apply write set.
- All automated tests, evaluation fixtures, and CI plots use synthetic data only. Never use the named real workbook or statements in CI, tracked fixtures, docs, logs, or generated artifacts.
- The actual Purpose tree, optional Tags, Merchant conventions, Flow mappings, and model auto-assignment policy are owner decisions. Synthetic fixtures may exercise example names but must not establish the owner's production taxonomy.

## Review Focus

- **Legacy and new workbook layouts:** exact `Date` versus `Date (MM,DD,YY)`, month-only versus year-qualified sheets, invalid dates, and a date whose year does not match a same-named month sheet must be accepted only through explicit adapters or fail closed. Pin to `test_inspect_schema_supports_date_alias_and_period_sheets`, `test_read_snapshot_rejects_wrong_year_destination`, and migration reconciliation tests in Tasks 2–4.
- **A recurring merchant with multiple real purposes:** repeated normalized descriptions with conflicting legacy labels must not generate one bulk rule or erase row-specific context. Pin to `test_migration_groups_conflicting_legacy_labels_for_row_review` and `test_alias_does_not_assign_ambiguous_purpose` in Tasks 4–5.
- **Sparse labels and unseen/high-cardinality descriptions:** insufficient evidence, invalid taxonomy output, low-confidence predictions, and disagreement between alias and model must abstain without silently assigning. Pin to `test_classifier_abstains_for_sparse_or_unseen_examples`, `test_grouped_evaluation_prevents_description_leakage`, and policy-default tests in Task 6.
- **Invalid or stale Excel/R decisions:** unknown/inactive IDs, broken parent paths, invalid review states, changed taxonomy, stale workbook fingerprints, and an open Excel lock must not train or write. Pin to `test_excel_label_validation_fails_closed`, `test_stale_taxonomy_invalidates_review`, and existing writer-lock/fingerprint tests extended in Tasks 3, 5, and 7.
- **Cash-flow and small-month analytics:** income, transfers, refunds/credits, unknown-purpose expenses, zero denominators, and months too small for meaningful clustering must be handled distinctly; no cluster may be called Food. Pin to `test_food_share_excludes_non_purchases_and_reports_coverage` and `test_kmeans_suppresses_small_periods_and_keeps_cluster_ids_provisional` in Task 9.

---

## Repository Map and File Responsibilities

Observed repository baseline: `finance_workflow/` is the shared Python package; `finance_workflow/workbook.py` reads snapshots and exposes fingerprints; `finance_workflow/operations.py` owns preview/apply; `finance_workflow/categories.py` contains flat exact/prefix rules; `finance_workflow/template.py` creates the current blank workbook; `R/modules/python_bridge.R` selects the repo venv; `R/modules/import_review.R` and `R/app.R` provide the existing import flow; `R/modules/dashboard.R` and `transactions.R` normalize dashboard rows. Tests already use synthetic workbook/statement fixtures. `requirements.txt` currently has no pandas, NumPy, scikit-learn, or Matplotlib declaration.

Planned boundaries (create only where the task needs them; preserve existing module patterns):

- `finance_workflow/taxonomy.py` — taxonomy/merchant/label records, hierarchy validation, stable taxonomy fingerprint, and review-state validation.
- `finance_workflow/classification.py` — approved deterministic alias matching, pandas training-data preparation, local model fit/evaluation/recommendation, and abstention policy; no workbook writes.
- `finance_workflow/migration.py` — read-only migration grouping/preview and separate-candidate creation/reconciliation.
- `finance_workflow/dataframe.py` — typed, local conversion of snapshots to pandas frames used by model and analytics code; no workbook IO.
- `finance_workflow/analytics.py` — pandas month/taxonomy rollups and exploratory K-means result; no semantic naming of clusters.
- `finance_workflow/models.py`, `schema.py`, `workbook.py`, `operations.py`, and `template.py` — typed snapshot/schema/preview contracts and the guarded sole-writer path.
- `R/modules/classification.R` — typed bridge helpers and UI-facing tree/group/decision transformations; `R/app.R` composes the dashboard and keeps the existing local host and apply confirmation.
- `tests/fixtures/` and `R/tests/testthat/` — synthetic examples for taxonomy, migration, classification, Excel validation, analytics, and R conversions. Do not place workbook exports or real-ledger samples here.

## Task 1: Define the taxonomy, assignment, and policy contracts

**Files:**

- Create: `finance_workflow/taxonomy.py`
- Modify: `finance_workflow/models.py`
- Modify: `requirements.txt`
- Create: `tests/test_taxonomy.py`
- Create: `tests/fixtures/taxonomy.py`

**Interfaces:**

- `TaxonomyNode(label_id: str, dimension: Literal["purpose", "tag", "flow"], display_name: str, parent_id: str | None, active: bool)`.
- `Merchant(merchant_id: str, display_name: str, active: bool)` and `MerchantAlias(alias_id: str, merchant_id: str, normalized_pattern: str, match_type: Literal["exact", "prefix"], active: bool)`.
- `TransactionLabel(transaction_id: str, dimension: Literal["purpose", "tag", "flow"], label_id: str, assignment_method: Literal["manual", "approved_rule", "model", "legacy"], review_status: Literal["pending", "owner-approved"])`.
- `ClassificationAssignment(transaction_id: str | None, flow_id: str | None, purpose_leaf_id: str | None, tag_ids: tuple[str, ...], merchant_id: str | None, assignment_method: str, confidence: float | None, rationale: str, review_status: str)`.
- `validate_taxonomy(nodes) -> tuple[ValidationIssue, ...]` checks unique IDs, valid dimensions, active parents, acyclic Purpose paths, leaf-only Purpose assignments, and no parent-child links for Tags/Flow. `taxonomy_fingerprint(nodes, aliases) -> str` returns a stable hash over normalized active definitions.
- `ClassifierPolicy` carries `allow_model_auto_assign=False` initially and explicit per-facet/class support and measured-risk gates; unapproved or absent gates cannot enable model auto-assignment.

- [x] **Step 1: Write failing contract and taxonomy tests**

  Add `test_taxonomy_rejects_duplicate_ids_and_cycles`, `test_purpose_assignment_requires_active_leaf`, `test_tags_are_independent_nonhierarchical_labels`, `test_invalid_review_state_is_pending`, and `test_taxonomy_fingerprint_is_stable_and_changes_on_edit`. Fixture vocabulary is synthetic and deliberately distinguishes Flow, Purpose, and Tags.

- [x] **Step 2: Run the focused tests to verify they fail**

  Run: `pytest tests/test_taxonomy.py -q`
  Expected: FAIL because the taxonomy records and validators do not exist.

- [x] **Step 3: Implement the contract and fail-closed validators**

  Add the records and functions above. Preserve the repository's immutable dataclass conventions. Treat every review-state value other than exactly `owner-approved` as pending; do not silently repair invalid IDs.

- [x] **Step 4: Add analysis dependency floors compatible with Python 3.10+**

  Add pandas, NumPy, scikit-learn, and Matplotlib to `requirements.txt` at floors verified from package metadata to support Python 3.10. Retain openpyxl as the workbook writer dependency and do not add a remote-model/runtime-download dependency.

- [x] **Step 5: Run focused taxonomy tests and commit**

  Run: `pytest tests/test_taxonomy.py -q`
  Expected: PASS, including hierarchy cycle and invalid approval-state cases.

  Commit only the taxonomy contract, dependencies, and synthetic tests with `feat: add hierarchical classification contracts`.

## Task 2: Read legacy and year-qualified workbook schemas safely

**Files:**

- Create: `finance_workflow/dataframe.py`
- Modify: `finance_workflow/models.py`
- Modify: `finance_workflow/schema.py`
- Modify: `finance_workflow/workbook.py`
- Modify: `tests/fixtures/workbooks.py`
- Modify: `tests/test_workbook_schema.py`
- Create: `tests/test_workbook_snapshot_classification.py`

**Interfaces:**

- Add `period: str | None` and `transaction_id: str | None` to `LedgerTransaction`; keep `month` and source sheet/row for compatibility and traceability.
- Add taxonomy nodes, merchants/aliases, transaction labels, and validation issues to `WorkbookSchema`/`WorkbookSnapshot` without returning raw workbook objects.
- `period_for_transaction(sheet_name: str, date_value: date | datetime | str | None) -> str | None` parses an explicit year-month sheet or validates a supported legacy month-only sheet against its date; it never routes by month name alone when the year is known to conflict.
- Recognize exact `Date` and the specified `Date (MM,DD,YY)` alias through a strict adapter. Keep unknown headers/dates blocking writes.

- [x] **Step 1: Add synthetic schema and snapshot tests**

  Extend fixtures to build canonical month-only and year-qualified sheets, the date-header alias, malformed dates, and wrong-year destinations. Add `test_inspect_schema_supports_date_alias_and_period_sheets`, `test_read_snapshot_exposes_period_and_classification_tables`, and `test_read_snapshot_rejects_wrong_year_destination`.

- [x] **Step 2: Run focused tests to confirm they fail**

  Run: `pytest tests/test_workbook_schema.py tests/test_workbook_snapshot_classification.py -q`
  Expected: FAIL on unsupported alias/period/classification metadata assertions.

- [x] **Step 3: Implement strict schema adapters and typed reads**

  Update `inspect_schema()` and `read_snapshot()` to map header names to source columns, parse periods explicitly, load classification sheets when present, preserve stable IDs, and return structured issues for malformed/inconsistent rows. Keep reads read-only and close workbooks on every path.

- [x] **Step 4: Build pandas frames at the analysis boundary**

  Implement `snapshot_frame(snapshot: WorkbookSnapshot) -> pandas.DataFrame` in `finance_workflow/dataframe.py` with stable column names and nullable types. Keep dataclasses at public Python/R boundaries; do not put pandas objects into Shiny state or serialized preview contracts.

- [x] **Step 5: Run schema/snapshot tests and commit**

  Run: `pytest tests/test_workbook_schema.py tests/test_workbook_snapshot_classification.py -q`
  Expected: PASS for canonical and adapted layouts; mismatched year, malformed date, invalid label link, and unknown schema remain fail-closed.

  Commit with `feat: read period-aware classification workbook schemas`.

## Task 3: Extend the canonical template and synthetic preservation fixtures

**Files:**

- Modify: `finance_workflow/template.py`
- Modify: `finance_workflow/schema.py`
- Modify: `tests/fixtures/workbooks.py`
- Modify: `tests/test_finance_template.py`
- Modify: `tests/test_workbook_operations.py`

**Interfaces:**

- Extend `_build_workbook()` to produce the existing ledger contract plus a stable `Transaction ID` field and readable `Taxonomy`, `Merchants`, `Merchant Aliases`, `Transaction Labels`, and `Monthly Analysis` tables. Keep each monthly ledger's existing fact columns and Balance formula behavior.
- Use a readable, unambiguous month-year period convention of `YYYY-MM` for new period sheets; schema adapters may still read previously supported named month and year-qualified tabs.
- Keep `create_finance_template(path, *, replace_existing=False) -> Path` replacement semantics unchanged.

- [x] **Step 1: Extend synthetic preservation tests first**

  Add `test_template_contains_classification_tables_and_transaction_ids`, `test_classification_validations_use_active_taxonomy`, and `test_append_preserves_new_tables_formulas_validation_and_charts`. Assert table names/ranges, stable-ID column, valid constrained values, and retention of the existing formulas/styles/tables/conditional formatting after an append.

- [x] **Step 2: Run focused tests and verify expected failure**

  Run: `pytest tests/test_finance_template.py tests/test_workbook_operations.py -q`
  Expected: FAIL because new classification tables and validations are absent.

- [x] **Step 3: Implement template sheets and validations**

  Add empty, versioned taxonomy/merchant/link tables and the summary scaffold with synthetic-neutral headers only. Use stable IDs (UUID strings) for persisted transaction rows. Do not invent the owner's Purpose tree, Merchant registry, or Tags in the production template.

- [x] **Step 4: Preserve and prove workbook features using generated fixtures**

  Extend the synthetic supported workbook with the new tables/charts/validation features. Update the feature-preservation checks to stop writes if any required table, formula, table range, validation, style, or chart is lost.

- [x] **Step 5: Run focused template/preservation tests and commit**

  Run: `pytest tests/test_finance_template.py tests/test_workbook_schema.py tests/test_workbook_operations.py -q`
  Expected: PASS without reading or modifying any real workbook.

  Commit with `feat: add classification tables to finance template`.

## Task 4: Build a reversible legacy-workbook migration preview and candidate

**Files:**

- Create: `finance_workflow/migration.py`
- Modify: `finance_workflow/models.py`
- Modify: `finance_workflow/workbook.py`
- Modify: `finance_workflow/template.py`
- Create: `tests/test_migration.py`
- Modify: `tests/fixtures/workbooks.py`

**Interfaces:**

- `MigrationGroup(normalized_key: str, transaction_ids: tuple[str, ...], legacy_label_counts: Mapping[str, int], needs_row_review: bool)` contains no raw description in report/log output; the local review UI may display source descriptions only to the owner.
- `preview_migration(source_path: Path) -> MigrationPreview` reads only the selected workbook, assigns deterministic preview IDs, summarizes label coverage/conflicts, and reports reconciliation inputs without writing.
- `MigrationDecision(transaction_id: str, flow_id: str | None, purpose_leaf_id: str | None, tag_ids: tuple[str, ...], merchant_id: str | None, merchant_alias_id: str | None, owner_approved: bool)` captures only explicit owner choices. `MigrationResult(candidate_path: str, source_fingerprint: str, candidate_fingerprint: str, source_row_count: int, candidate_row_count: int, income_total: float, expense_total: float, issues: tuple[ValidationIssue, ...])` contains reconciliation facts, not transaction rows.
- `build_migration_candidate(source_path: Path, candidate_path: Path, *, taxonomy: Sequence[TaxonomyNode], merchants: Sequence[Merchant], aliases: Sequence[MerchantAlias], decisions: Sequence[MigrationDecision], confirmed: bool) -> MigrationResult` refuses source/candidate path equality and existing candidate overwrite; it preserves the source, writes to a temporary sibling copy using openpyxl, preserves original Category in an audit column/table, validates/reconciles the candidate, and atomically creates the separate candidate only after explicit confirmation. Only explicitly approved decisions/aliases become `owner-approved`/active.

- [x] **Step 1: Write migration preview/candidate tests**

  Add `test_migration_preview_is_read_only`, `test_migration_groups_conflicts_for_row_review`, `test_migration_candidate_preserves_legacy_values_and_source`, `test_migration_requires_explicit_decisions_for_approval`, `test_migration_refuses_overwrite_or_same_path`, and `test_migration_reconciles_counts_and_flow_totals`. Fixtures contain synthetic rows with repeated consistent/conflicting labels, blanks, and sparse values.

- [x] **Step 2: Run focused migration tests to confirm failure**

  Run: `pytest tests/test_migration.py -q`
  Expected: FAIL because migration preview and candidate builder do not exist.

- [x] **Step 3: Implement read-only evidence grouping**

  Use pandas grouping on normalized description/merchant candidates to present aggregate legacy-label distributions. Do not equate a seller with one purpose. Offer group approval only for internally consistent groups; require row choices for conflicting groups or unclear meaning. Legacy labels are migration clues, never auto-approved training data.

- [x] **Step 4: Implement candidate-only migration and reconciliation**

  Copy the source to a temporary sibling for a new, owner-selected candidate path; add stable IDs, preserve legacy values and sheet/row provenance, write only validated taxonomy/merchant/link tables, and compare transaction count plus Income/Expenses totals before returning success. Recheck the source fingerprint immediately before atomically creating the separate candidate. Never replace the source. Reuse backup/fingerprint/lock/atomic validation for subsequent changes to the candidate.

- [x] **Step 5: Run migration tests and commit**

  Run: `pytest tests/test_migration.py tests/test_workbook_operations.py -q`
  Expected: PASS; the source bytes remain identical in all candidate tests and unreconciled candidates are rejected.

  Commit with `feat: add reversible workbook categorization migration`.

## Task 5: Persist approved labels and explainable merchant rules

**Files:**

- Create: `finance_workflow/labels.py`
- Modify: `finance_workflow/taxonomy.py`
- Modify: `finance_workflow/operations.py`
- Modify: `tests/fixtures/taxonomy.py`
- Create: `tests/test_labels.py`

**Interfaces:**

- `validate_transaction_labels(snapshot: WorkbookSnapshot, labels: Sequence[TransactionLabel]) -> tuple[ValidationIssue, ...]` verifies transaction IDs, dimensions, active IDs, parent/leaf rules, unique Purpose/Flow assignment, multi-Tag links, and review state.
- `classify_with_approved_rules(description: str, aliases: Sequence[MerchantAlias], taxonomy: Sequence[TaxonomyNode]) -> ClassificationAssignment` returns an assignment only for one nonconflicting approved alias/rule; otherwise it abstains with a reason.
- `approve_classification(transaction_id: str, assignment: ClassificationAssignment) -> tuple[TransactionLabel, ...]` emits validated owner-approved link rows; it does not write a workbook itself.

- [x] **Step 1: Write failing label/rule tests**

  Add `test_pending_labels_are_excluded_from_training`, `test_invalid_inactive_and_wrong_dimension_links_fail_closed`, `test_one_purpose_leaf_allows_many_tags`, `test_conflicting_aliases_abstain`, `test_merchant_can_have_multiple_purposes`, and `test_owner_approval_is_explicit`.

- [x] **Step 2: Run focused tests to verify failure**

  Run: `pytest tests/test_labels.py -q`
  Expected: FAIL because transaction-link validation and rule assignment do not exist.

- [x] **Step 3: Implement validation and owner-approved rule matching**

  Reuse normalization style from `categories.py`, but move the feature's semantic contract to taxonomy IDs. Preserve `suggest_category()` until legacy import tests are migrated; do not break the unrelated flat-category path before the new path is integrated.

- [x] **Step 4: Connect validation to workbook reads/previews**

  Return privacy-safe structured issue codes for invalid IDs, broken paths, and status values. Do not include raw transaction text in issue messages or audit logs. Ensure pending rows remain visible and never become training data.

- [x] **Step 5: Run label and existing category tests; commit**

  Run: `pytest tests/test_labels.py tests/test_categories.py tests/test_workbook_schema.py -q`
  Expected: PASS with old rule behavior intact and new invalid assignments held pending.

  Commit with `feat: validate approved taxonomy and merchant assignments`.

## Task 6: Add a local supervised baseline, grouped evaluation, and abstention

**Files:**

- Create: `finance_workflow/classification.py`
- Modify: `finance_workflow/taxonomy.py`
- Create: `tests/test_classification.py`
- Create: `tests/fixtures/classification.py`
- Modify: `requirements.txt` (only if dependency floors from Task 1 need adjustment)

**Interfaces:**

- `build_reviewed_dataset(snapshot: WorkbookSnapshot) -> pandas.DataFrame` uses only `owner-approved` labels from the selected snapshot and excludes pending/legacy guesses, synthetic test data, statement preview rows, and backup copies.
- `fit_local_classifiers(dataset: pandas.DataFrame, *, random_state: int = 42) -> ModelBundle | None` trains in memory using word/character TF-IDF features and a scikit-learn linear baseline; Purpose leaf and independent Tags are separate outputs. Dates, amounts, balances, receipts, and row order are excluded from semantic features.
- `evaluate_local_classifiers(dataset: pandas.DataFrame, *, random_state: int = 42) -> EvaluationReport` uses chronological plus normalized-description/merchant-grouped holdouts and reports rule/majority baselines, per-class precision/recall, macro-F1, coverage/abstention, and false-auto-assignment rate.
- `recommend_classification(description: str, *, taxonomy, aliases, model: ModelBundle | None, policy: ClassifierPolicy) -> ClassificationAssignment` prefers a single approved rule; disagreement, invalid path, insufficient support, or inadequate measured policy returns pending with a concise evidence rationale.
- Default policy has `allow_model_auto_assign=False`; model recommendations are suggestions only until a measured per-facet/class policy is explicitly owner-approved. No model/vocabulary artifact is persisted.

- [x] **Step 1: Write failing data leakage, metric, and abstention tests**

  Add `test_training_data_contains_only_owner_approved_active_workbook_labels`, `test_grouped_evaluation_prevents_description_leakage`, `test_report_includes_per_label_and_coverage_metrics`, `test_classifier_abstains_for_sparse_or_unseen_examples`, `test_model_features_exclude_dates_amounts_balances_and_receipts`, and `test_model_auto_assignment_disabled_without_approved_policy`. Assert tests use only synthetic fixture strings and exact expected coverage/status, not model internals.

- [x] **Step 2: Run focused classification tests to verify failure**

  Run: `pytest tests/test_classification.py -q`
  Expected: FAIL because dataset assembly, evaluation, and recommendation contracts do not exist.

  - [x] **Step 3: Implement pandas dataset and local baseline**

  Build a clean typed frame from approved labels, normalize descriptions in memory, and train separate purpose/tag estimators only when their labels have evaluable support. Use a deterministic random seed. Keep exact source text out of returned reports and logs.

- [x] **Step 4: Implement grouped temporal evaluation and policy-gated abstention**

  Prevent normalized duplicates/merchant groups crossing the validation split. Compute per-class metrics and coverage-risk curves. Never encode an arbitrary precision threshold as approved; leave model auto-assignment disabled until the owner reviews measured results and selects a threshold/support gate.

- [x] **Step 5: Run classification/privacy tests and commit**

  Run: `pytest tests/test_classification.py tests/test_labels.py -q`
  Expected: PASS; sparse/unseen/conflicting examples remain pending, and serialized evaluation results contain aggregate metrics only.

  Commit with `feat: add privacy-local supervised classification baseline`.

## Task 7: Integrate classification decisions into preview and guarded apply

**Files:**

- Modify: `finance_workflow/models.py`
- Modify: `finance_workflow/operations.py`
- Modify: `finance_workflow/workbook.py`
- Modify: `finance_workflow/schema.py`
- Modify: `tests/test_workbook_operations.py`
- Modify: `tests/test_end_to_end.py`
- Modify: `tests/fixtures/statements.py`

**Interfaces:**

- Extend `RowProposal` with a typed `classification: ClassificationAssignment | None` and preserve existing duplicate evidence/decision fields.
- Extend `ChangePreview` with `taxonomy_fingerprint: str` and stable source fingerprint. `preview_import(..., *, policy: ClassifierPolicy | None = None)` resolves approved rules first, then provides model suggestions; unresolved required Purpose, Flow, or duplicate decisions block apply.
- Add `resolve_import_decisions(preview: ChangePreview, decisions: Sequence[ImportDecision]) -> ChangePreview`; every accepted/corrected value is validated against the preview taxonomy and explicitly marked owner-approved before apply.
- `apply_preview(workbook_path, preview, *, confirmed)` rechecks workbook/taxonomy fingerprints, requires all new rows to have valid required Purpose/Flow, preserves writer lock/backup/atomic validation, and excludes every `skip` decision from the write set.

- [x] **Step 1: Add end-to-end failing preview/apply tests**

  Add `test_import_preassigns_only_established_rule_and_reviews_novel_row`, `test_import_requires_purpose_before_apply`, `test_taxonomy_change_invalidates_reviewed_preview`, `test_skipped_duplicate_never_enters_write_set`, `test_apply_keeps_confirmation_lock_backup_and_atomic_guards`, and `test_import_routes_to_matching_year_period_only`.

- [x] **Step 2: Run focused tests to confirm failure**

  Run: `pytest tests/test_workbook_operations.py tests/test_end_to_end.py -q`
  Expected: FAIL for taxonomy decisions, required facet resolution, skip filtering, or stale-taxonomy checks not yet present.

- [x] **Step 3: Add prediction and reviewed-decision data to proposals**

  `preview_import` must distinguish approved deterministic assignments, model suggestions, and unresolved exceptions. It must not treat a prediction or legacy value as approval; duplicates remain independently deterministic and human-reviewed.

- [x] **Step 4: Enforce fail-closed apply and period routing**

  Reject unresolved required facets, invalid IDs, stale taxonomy/workbook state, mismatched year destination, or failed preservation/reconciliation. Generate stable UUID transaction IDs for newly committed rows. Apply only accepted proposals; `skip` means no workbook write for that proposal.

- [x] **Step 5: Run operations/end-to-end safety tests and commit**

  Run: `pytest tests/test_workbook_operations.py tests/test_end_to_end.py tests/test_import_cli.py -q`
  Expected: PASS; legacy confirmation, backup, writer lock, fingerprint, atomic replacement, and metadata-only audit behavior remain intact.

  Commit with `feat: gate imports on reviewed classification decisions`.

## Task 8: Add R/Shiny taxonomy browsing and human review workflows

**Files:**

- Create: `R/modules/classification.R`
- Modify: `R/modules/python_bridge.R`
- Modify: `R/modules/import_review.R`
- Modify: `R/modules/transactions.R`
- Modify: `R/app.R`
- Create: `R/tests/testthat/test-classification-review.R`
- Modify: `R/tests/testthat/test-dashboard.R`

**Interfaces:**

- Bridge helpers return plain R lists/data.frames for `taxonomy`, `merchant_aliases`, `transaction_labels`, assignments, and aggregate reports; never leak Python model or pandas objects into UI state.
- `classification_review_rows(snapshot)` exposes transaction/source traceability, current Purpose path, Merchant, Tags, assignment method/status, confidence/evidence summary, and exception reason for local review.
- `resolve_classification_review(preview, decisions)` validates selections through Python before producing a new staged preview; existing `apply_reviewed_change()` remains the only write route.

- [x] **Step 1: Add R unit tests for conversion and review behavior**

  Add `test_review_rows_show_purpose_merchant_and_multiple_tags`, `test_tree_filter_keeps_parent_context`, `test_group_acceptance_refuses_mixed_legacy_evidence`, `test_unresolved_new_import_blocks_apply`, and `test_r_bridge_returns_plain_values_not_python_objects`.

- [x] **Step 2: Run focused R tests to confirm failure**

  Run: `Rscript -e 'testthat::test_file("R/tests/testthat/test-classification-review.R")'`
  Expected: FAIL because the classification bridge/view helpers do not exist.

- [x] **Step 3: Implement typed bridge/view helpers**

  Keep conversions explicit in `python_bridge.R` and classify display transformations in `classification.R`. Show method/evidence and abstention reasons without exposing model internals or writing a prediction as an approval.

- [x] **Step 4: Add the R/Shiny review surfaces**

  In `R/app.R`, add Purpose tree drill-down, distinct Merchant/Tags filters, merchant alias/context details, consistent-group review, row-level exception queue, multi-tag selection, and a preview section separating established assignments from unresolved choices. Preserve localhost binding, duplicate review, final explicit Apply, and staged preview invalidation.

- [x] **Step 5: Run all R tests and commit**

  Run: `Rscript -e 'testthat::test_dir("R/tests/testthat")'`
  Expected: PASS; old dashboard traceability, Python bridge selection, and reviewed-edit safeguards still work.

  Commit with `feat: add hierarchical classification review to Shiny`.

## Task 9: Add transparent monthly Food shares and exploratory K-means

**Files:**

- Create: `finance_workflow/analytics.py`
- Modify: `finance_workflow/models.py`
- Create: `tests/test_classification_analytics.py`
- Create: `tests/fixtures/analytics.py`
- Modify: `R/modules/dashboard.R`
- Modify: `R/app.R`
- Create: `R/tests/testthat/test-classification-analytics.R`

**Interfaces:**

- `FoodShareReport` includes period, gross eligible purchase amount/count denominators, approved Food numerator amounts/counts, classified-only shares, purpose coverage by count and amount, and separate excluded transfer/income/refund aggregates. `food_purpose_ids` includes the selected Food node and its active descendants. It contains no row text/IDs.
- `build_food_share(snapshot, *, period: str, food_purpose_ids: frozenset[str]) -> FoodShareReport` uses pandas groupby and explicit approved Flow/Purpose links. Unknown-purpose expenses stay in all-purchase denominators but not Food numerators. Refund/credit netting is omitted unless explicit owner-approved mapping exists.
- `ClusterReport` includes period, chosen cluster count, stability/quality diagnostics, anonymized per-cluster aggregate descriptors, and an explicit provisional marker; cluster IDs never map to taxonomy IDs.
- `discover_clusters(snapshot, *, period: str, n_clusters: int, random_state: int = 42) -> ClusterReport` uses local normalized text/merchant features, NumPy for numeric feature/scoring operations, and scaled numeric spending only for explicitly selected spending-pattern analysis. It returns a suppressed/insufficient-data result for small periods. `cluster_members(snapshot, report, cluster_id) -> tuple[LedgerTransaction, ...]` supplies source-traceable member rows only for deliberate display in the local Shiny session; it is not part of persisted reports or logs.
- `render_cluster_diagnostic(report: ClusterReport) -> bytes` returns an in-memory Matplotlib PNG limited to aggregate cluster sizes/quality diagnostics. R/Shiny embeds the bytes in the local page without writing a durable plot file. Tests/CI render only synthetic reports.

- [x] **Step 1: Write failing report and cluster tests**

  Add `test_food_share_excludes_non_purchases_and_reports_coverage`, `test_unknown_purpose_stays_in_all_purchase_denominator`, `test_zero_denominator_is_reported_without_division_error`, `test_refund_is_separate_without_approved_link`, `test_kmeans_suppresses_small_periods_and_keeps_cluster_ids_provisional`, and `test_report_omits_transaction_details`.

- [x] **Step 2: Run focused Python/R tests to confirm failure**

  Run: `pytest tests/test_classification_analytics.py -q`
  Expected: FAIL because the classification report and clustering API do not exist.

- [x] **Step 3: Implement pandas Food share aggregation**

  Derive gross purchase expenses from explicit Flow mapping; exclude income/transfers, keep unknown Purpose in all-purchase denominator, and report refund/credit values separately. Return gross spend share, purchase-count share, classified-only share, and classification coverage with clear denominator labels.

- [x] **Step 4: Implement opt-in local K-means discovery and plots**

  Use fixed seed and selected month; validate `n_clusters`, suppress insufficient/singleton input, label clusters only with provisional IDs, and never feed cluster output into classification or import. Do not persist real-data plot files or log member descriptions.

- [x] **Step 5: Add R display and run analytics tests; commit**

  Add dashboard panels for Food spend/count shares, classified coverage, exclusions, and a separate provisional cluster exploration view. Run `pytest tests/test_classification_analytics.py -q` and `Rscript -e 'testthat::test_file("R/tests/testthat/test-classification-analytics.R")'`.
  Expected: PASS; R sees aggregate reports and does not create category labels from clusters.

  Commit with `feat: add food-share and exploratory spending analytics`.

## Task 10: Complete the Excel review and summary workflow

**Files:**

- Modify: `finance_workflow/models.py`
- Modify: `finance_workflow/schema.py`
- Modify: `finance_workflow/workbook.py`
- Modify: `finance_workflow/operations.py`
- Modify: `finance_workflow/template.py`
- Modify: `tests/test_finance_template.py`
- Modify: `tests/test_workbook_operations.py`
- Create: `tests/test_excel_classification.py`
- Modify: `README.md`

**Interfaces:**

- Workbook tables are authoritative: `Taxonomy`, `Merchants`, `Merchant Aliases`, and normalized `Transaction Labels`. The month-sheet Transaction ID is stable; Purpose is one leaf link; multiple Tags are multiple rows; Flow remains separate; legacy Category is retained as an audit value during migration.
- `validate_excel_classification(snapshot) -> tuple[ValidationIssue, ...]` validates manual edits on every Python/R refresh; valid edits only become approved when Review Status is explicitly `owner-approved`.
- Add `WorkbookTableProposal(sheet_name: str, table_name: str, rows: tuple[Mapping[str, object], ...])` to `ChangePreview.table_proposals`. `preview_summary_refresh(workbook_path: Path) -> ChangePreview` builds month summary table proposals/charts from the validated snapshot; `apply_preview` writes only allowed generated-summary tables using the standard fingerprint/lock/backup/atomic checks and updates a generated-at/taxonomy-version marker so stale summaries are visible.

- [x] **Step 1: Write failing Excel-edit and summary-refresh tests**

  Add `test_excel_label_validation_fails_closed`, `test_pending_excel_edit_does_not_train`, `test_owner_approved_excel_edit_enters_training_set`, `test_summary_refresh_uses_approved_labels_only`, `test_summary_refresh_requires_confirmation_and_preserves_features`, and `test_summary_version_marks_stale_after_taxonomy_change`.

- [x] **Step 2: Run focused Excel tests to verify failure**

  Run: `pytest tests/test_excel_classification.py tests/test_workbook_operations.py -q`
  Expected: FAIL because workbook-backed label validation and refresh preview do not exist.

- [x] **Step 3: Implement table validation and explicit Excel approval semantics**

  On every refresh/read, validate IDs, active state, dimension, parent path, and status. Unknown/invalid status is pending. Do not let a suggested value, free-text legacy Category, or cluster ID become training evidence.

- [x] **Step 4: Implement protected workbook summary refresh**

  Write summary rows/charts only from validated reports through openpyxl and the common preview/apply pipeline. Require an explicit confirmation and refuse stale previews, locked files, unsupported workbook features, and failed summary reconciliation. Show a freshness marker so direct Excel edits are not mistaken for a refreshed report.

- [x] **Step 5: Document and verify the Excel workflow; commit**

  Document how to inspect/edit the tables, set the explicit approval status, close Excel before programmatic refresh, and review the generated summary freshness marker. Run `pytest tests/test_excel_classification.py tests/test_finance_template.py tests/test_workbook_operations.py -q`.
  Expected: PASS and workbook preservation remains proven on synthetic fixtures.

  Commit with `feat: add validated Excel classification workflow`.

## Task 11: Integrate migration/review UX, evaluation gate, and operating documentation

**Files:**

- Modify: `R/app.R`
- Modify: `R/modules/classification.R`
- Modify: `R/modules/import_review.R`
- Modify: `mpesa_import.py`
- Modify: `README.md`
- Modify: `docs/quickstart.md`
- Modify: `docs/cheatsheet.md`
- Create: `tests/test_classification_cli.py`
- Modify: `tests/test_end_to_end.py`
- Modify: `.github/workflows/tests.yml`

**Interfaces:**

- Provide an explicit local migration-preview/candidate command or equivalent Shiny action that shows aggregates/conflict counts first and requires a distinct candidate path plus confirmation to create it. Never auto-select that candidate as the active workbook.
- Provide an evaluation summary action that reports grouped metrics and coverage without row text. Model auto-assignment remains disabled unless the owner reviews metrics and explicitly sets an approved policy; enabled model outputs still abstain when support/validity gates fail.
- Update quickstart/cheatsheet for taxonomy setup, owner approvals, suggestion versus auto-assignment behavior, data-sparse abstention, Excel refresh, Food-share denominators, provisional clustering, and rollback to untouched source/backup.

- [x] **Step 1: Add failing workflow-gate and privacy tests**

  Add `test_migration_cli_requires_separate_candidate_and_confirmation`, `test_candidate_is_not_implicitly_selected`, `test_model_policy_stays_suggest_only_until_approved`, `test_no_transaction_text_in_evaluation_or_audit_output`, and an end-to-end synthetic path covering migration candidate → explicit taxonomy labels → import preview → decision review → confirmed apply → report.

- [x] **Step 2: Run focused tests to verify the release gates fail closed**

  Run: `pytest tests/test_classification_cli.py tests/test_end_to_end.py -q`
  Expected: FAIL until migration and model-policy gates are wired end to end.

- [x] **Step 3: Wire migration preview, candidate selection, and model evaluation controls**

  Keep source/candidate selection explicit. Display grouped diagnostics without writing. Require separate confirmation for candidate creation and active-workbook selection; selection is a user configuration decision and never follows migration automatically. Model suggestions may be reviewed without enabling model auto-assignment.

- [x] **Step 4: Update operating documentation and privacy boundaries**

  Explain that legacy categories are not ground truth; the owner defines Purpose/Tags/Merchants/Flow; old workbook remains unchanged; exact rule preassignment differs from model suggestions; all unknown or conflicting new rows require review; cluster names have no semantic status; and Food shares disclose denominator, exclusions, and coverage.

  Before editing the already-modified quickstart/cheatsheet, inspect their existing diffs and preserve unrelated edits; update only relevant hunks.

- [x] **Step 5: Run the full synthetic test suites and commit**

  Run: `pytest -q`
  Run: `Rscript -e 'testthat::test_dir("R/tests/testthat")'`
  Update CI to test at least Python 3.10 and 3.12 on its existing macOS/Windows matrix. Expected: PASS on supported Python versions and both operating systems, with no real workbook/statement reads and no private artifacts.

  Commit only intended source, docs, and synthetic tests with `feat: complete supervised ledger categorization iteration`.

## Task 12: Final privacy, preservation, compatibility, and release review

**Files:**

- Review: all changed files from Tasks 1–11
- Review: `.gitignore`, `.github/workflows/tests.yml`, `requirements.txt`, generated/staged file list

**Interfaces:**

- No new runtime API. This is the release gate for the full feature.

- [x] **Step 1: Verify test and platform coverage**

  Run: `pytest -q` and `Rscript -e 'testthat::test_dir("R/tests/testthat")'`.
  Expected: both suites pass using synthetic fixtures only; verify package floors install under the repository's Python 3.10+ support and R/reticulate uses the same `.venv`.

- [x] **Step 2: Verify preservation and stale-preview behavior**

  Run focused synthetic cases for tables, formulas, validations, charts, styles, legacy date aliases, year routing, IDs, lock/fingerprint checks, source-unchanged migration, and failure cleanup. Expected: any unproven feature or mismatch blocks candidate/apply rather than falling back to a lossy rewrite.

- [x] **Step 3: Review privacy and local-only behavior**

  Inspect logs, errors, CLI output, Shiny outputs, reports, plots, fixtures, and test output for descriptions, amounts, merchant names, receipts, paths, model artifacts, or serialized private rows. Expected: only locally displayed detail; persisted logs and aggregate reports remain privacy-minimized.

- [x] **Step 4: Review the exact working tree and staged filenames**

  Run: `git status --short --branch`, `git diff --check`, and `git diff --cached --name-only`.
  Expected: pre-existing user edits remain unstaged/unmodified unless explicitly part of this iteration; only intended source/docs/synthetic test files are staged; no workbook, statement, backup, plot, model artifact, or generated transaction export appears.

- [x] **Step 5: Stop at owner approval gates**

  Present the migration aggregate preview for the owner to select the real Purpose/Tags/Merchant/Flow vocabulary, choose whether the validated candidate becomes active, and review the measured model auto-assignment policy. Until each decision is explicit, keep model preassignment disabled and preserve the original source workbook.

## Spec Coverage Self-Check

- Taxonomy dimensions, hierarchical Purpose, multi-tags, merchant aliases, approval states, invalid-path rejection: Tasks 1, 3, 5, 8, and 10.
- Critical legacy-label generalization limits and reversible, conflict-aware migration: Tasks 2 and 4.
- pandas data handling; NumPy/scikit-learn local supervised baseline; grouped temporal evaluation and sparse-label abstention: Tasks 1, 2, and 6.
- Established-criteria future import preassignment, per-row exceptions, duplicate independence, skip behavior, and protected apply: Task 7.
- R/Shiny tree, group/row review, method/rationale, tags, seller context, updated dashboard: Tasks 8–9.
- Excel taxonomy/alias/transaction-link tables, explicit approval status, monthly summaries/charts and freshness: Tasks 3 and 10.
- Food spend/count share, classified-only alternative, coverage, Flow/refund handling, K-means exploration, Matplotlib output: Task 9.
- Local-only privacy, no model artifact/runtime network dependency, synthetic-only tests, candidate/source separation, preservation and fail-closed safety: Global Constraints and Tasks 4, 6–7, 10–12.

## Execution Handoff

This plan has a tightly coupled sequence across workbook schema, the Python writer, model policy, and R/Excel surfaces. Native task-by-task execution is recommended so one implementer retains interface continuity, followed by an independent whole-branch review; do not begin implementation until the owner reviews this plan and confirms both the plan scope and execution approach.
