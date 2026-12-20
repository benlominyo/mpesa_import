# Hierarchical Ledger Categorization Remediation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the reviewed data-integrity, migration, classification, Shiny, and analytics gaps so approved ledger decisions are validated, persisted, and reviewable without weakening the existing guarded-write contract.

**Architecture:** Keep the existing Python workflow as the sole workbook reader/writer and make the fixes at its typed boundaries first: validate every import assignment, derive one applicable write set, and persist transaction labels/merchant rules in the same atomic workbook replacement as ledger rows. Then connect migration, local model evaluation, Shiny review, and analytics to those shared validated records. R remains a local presentation/decision surface through reticulate; it must not write workbooks itself.

**Tech Stack:** Python 3.10+, pandas, NumPy, scikit-learn, openpyxl, pytest; R Shiny, reticulate, testthat.

**Spec:** [Hierarchical, Multi-Label Ledger Categorization Design](../specs/2026-12-19-hierarchical-ledger-categorization-design.md); corrective evidence: the read-only review reported in the 2026-12-20 conversation.

## Global Constraints

- All transaction processing, classification, grouping, and plots remain local; do not use hosted AI, embeddings, telemetry, or remote notebooks.
- Python remains the only programmatic workbook writer; do not use `pandas.to_excel` or add an R workbook writer.
- Keep the existing workbook fingerprint, writer lock, backup, temporary-file validation, and atomic replacement authoritative.
- An import row is applicable only after explicit owner approval of one active Purpose leaf and valid selected Flow/Tags/Merchant; model output remains a suggestion unless the class-specific owner approval, support, and measured-risk policy gates pass.
- Preserve legacy category values; use stable transaction IDs and validated `Transaction Labels` rows, with labels pending unless explicitly approved.
- Unknown/inactive IDs, invalid paths, stale previews, unresolved duplicates, insufficient evidence, or failed reconciliation must fail closed with privacy-safe issues.
- Tests, fixtures, benchmarks, and generated diagnostics use synthetic data only; never commit a real workbook or transaction-level export.
- Keep the Shiny app bound to `127.0.0.1` by default and preserve explicit whole-preview Apply confirmation.

## Review Focus

- A mixed batch with one skipped duplicate and one accepted row must write only the accepted proposal; test the resulting workbook, not just the preview.
- Missing, pending, malformed, inactive, wrong-dimension, non-leaf, or nonexistent taxonomy/merchant assignments must block the entire apply before any write.
- An approved assignment must appear in the resulting `Transaction Labels` table and read back through `read_snapshot`; ledger append and labels/rules must be atomic.
- A legacy workbook without a Transaction ID column must receive deterministic, persisted IDs while the original remains byte-for-byte unchanged.
- Model evaluation must use real held-out predictions without group leakage; unlabeled rows must not become a synthetic `__absent__` target, and inference must use the fitted estimators or abstain.
- User-defined Flow IDs and requested cluster drill-downs must produce semantically correct reports and only members of the selected period/cluster.
- Cluster discovery must actually use the selected text/merchant or spending-pattern feature set and pass the requested `random_state` to fitting; returning a one-column amount partition is not the advertised exploratory analysis.

## Repository Map and File Responsibilities

- `finance_workflow/operations.py`: guarded import decisions, exact apply write set, atomic ledger/label/alias persistence.
- `finance_workflow/labels.py`: assignment validation and construction of persisted label links/rules.
- `finance_workflow/models.py`, `finance_workflow/taxonomy.py`, `finance_workflow/schema.py`, `finance_workflow/workbook.py`: shared records, taxonomy/merchant reads, stable IDs and read-back validation.
- `finance_workflow/migration.py`, `mpesa_import.py`: reversible legacy migration and explicit owner-supplied taxonomy/decision input.
- `finance_workflow/classification.py`: reviewed training dataset, grouped/chronological evaluation, calibrated local suggestions and abstention.
- `finance_workflow/analytics.py`: mapped Flow semantics, Food share, reproducible cluster assignment/drill-down.
- `R/modules/import_review.R`, `R/modules/classification.R`, `R/modules/dashboard.R`, `R/modules/python_bridge.R`, `R/app.R`: typed bridge, live row-level review and actual aggregate panels.
- Tests: `tests/test_workbook_operations.py`, `tests/test_labels.py`, `tests/test_migration.py`, `tests/test_classification.py`, `tests/test_classification_cli.py`, `tests/test_classification_analytics.py`, relevant `R/tests/testthat/` files.

## Approach and Scope Decision

The findings are cross-cutting but share one acceptance boundary: a reviewed classification must survive a safe workbook round trip and be exposed consistently to local review/reporting. A quick writer-only hotfix would leave the import UI and the meaning of evaluation/analytics broken; independent rewrites of the subsystems would risk mismatched IDs and review states. This plan therefore keeps one remediation sequence, with separate testable tasks and gates: fix persisted contracts first, then migration/model/UI/analytics, then run the integrated synthetic suite. Do not refactor unrelated money-pulse, PDF parsing, or legacy category behavior.

---

### Task 1: Make guarded import apply fail closed and persist its exact approved write set

**Files:**

- Modify: `finance_workflow/labels.py`
- Modify: `finance_workflow/operations.py`
- Modify: `finance_workflow/models.py` only if a typed apply result/table proposal field is required
- Test: `tests/test_labels.py`
- Test: `tests/test_workbook_operations.py`

**Interfaces:**

- Add `validate_import_assignment(assignment: ClassificationAssignment, taxonomy: Sequence[TaxonomyNode], merchants: Sequence[Merchant]) -> tuple[ValidationIssue, ...]` in `labels.py`. It validates active Purpose leaf, active Flow, unique active Tags of the right dimension, and a selected active Merchant; an import assignment with no Purpose is invalid. Apply this requirement to classification-enabled imports, not ordinary `preview_edits` rows.
- Preserve `resolve_import_decisions(preview, decisions) -> ChangePreview`; it remains immutable and only marks explicit owner decisions approved.
- `apply_preview(workbook_path, preview, *, confirmed) -> ApplyResult` resolves duplicate actions and computes `applicable_rows` once. It validates only applicable classification-enabled import rows (a deliberately skipped row needs no Purpose), then uses the same applicable list for ledger writes and metadata counts. It persists approved Purpose/Flow/Tag rows in `TransactionLabelsTable`; an explicitly approved merchant choice is stored as a normalized exact `MerchantAlias` in `MerchantAliasesTable`, and conflicting aliases block apply.

- [x] **Step 1: Write failing synthetic workbook tests**

  Add `test_mixed_duplicate_skip_does_not_write_skipped_row`, asserting only the non-skipped synthetic description/ID is present after apply; `test_all_duplicate_rows_skipped_do_not_write`, asserting no workbook mutation; `test_import_apply_rejects_missing_or_invalid_assignment`, parameterized over missing classification, pending assignment, unknown/inactive IDs, wrong dimensions, non-leaf Purpose, and unknown Merchant; and `test_approved_classification_and_merchant_rule_round_trip`, asserting labels and alias are present after `read_snapshot` and in the workbook tables.

- [x] **Step 2: Run the focused tests and confirm each new test fails for the reported reason**

  Run: `./.venv/bin/python -m pytest tests/test_labels.py tests/test_workbook_operations.py -q`
  Expected: new tests fail on skipped-row append, fail-open assignment cases, and missing persistence; existing tests remain otherwise unchanged.

- [x] **Step 3: Validate assignments and materialize the applicable write set**

  In `labels.py`, validate assignment IDs against the current snapshot’s taxonomy/merchant registry before writes. In `operations.py`, reject missing/pending/invalid import classifications, derive applicable proposals by excluding only duplicate decisions explicitly marked `skip`, and use that same list in row writes and privacy-safe audit counts. A skipped row must never be written even when another row is accepted.

- [x] **Step 4: Persist approved classification links and merchant rule with the ledger append**

  Extend the existing supported table-write path for `TransactionLabelsTable` and `MerchantAliasesTable`; append without replacing existing rows, extend each table range, and preserve the existing monthly-analysis replacement behavior. Re-read the temporary workbook and reject if new IDs/labels/aliases fail schema or label validation. Keep backup/lock/fingerprint/atomic replacement behavior unchanged.

- [x] **Step 5: Run focused and adjacent regression tests**

  Run: `./.venv/bin/python -m pytest tests/test_labels.py tests/test_workbook_operations.py tests/test_end_to_end.py -q`
  Expected: PASS; mixed skip writes only applicable rows, invalid assignments leave the original bytes unchanged, and valid labels round-trip.

- [x] **Step 6: Commit the guarded-import fix**

  ```bash
  git add finance_workflow/labels.py finance_workflow/operations.py finance_workflow/models.py tests/test_labels.py tests/test_workbook_operations.py
  git commit -m "fix: persist only validated import decisions"
  ```

---

### Task 2: Give legacy rows stable IDs and a usable owner-decision input path

**Files:**

- Modify: `finance_workflow/migration.py`
- Modify: `mpesa_import.py`
- Modify: `finance_workflow/models.py` only if migration input/result records need typed additions
- Test: `tests/test_migration.py`
- Test: `tests/test_classification_cli.py`
- Modify: `README.md` (migration usage and privacy-safe file format)

**Interfaces:**

- Add `stable_migration_transaction_id(source_fingerprint: str, source_sheet: str, source_row: int) -> str`; use UUID5 over those stable source coordinates, never transaction description or amount.
- `preview_migration(source_path) -> MigrationPreview` reports the same deterministic IDs that `build_migration_candidate` will persist.
- Extend migration CLI with optional local `--taxonomy-json PATH` and `--decisions-json PATH` inputs. Taxonomy JSON has `nodes`, `merchants`, and `aliases` arrays using the exact dataclass fields; decision JSON has a `decisions` array with `transaction_id`, optional `flow_id`, optional `purpose_leaf_id`, `tag_ids` (string array), optional `merchant_id`, optional `merchant_alias_id`, and required boolean `owner_approved`. Malformed or unknown IDs block candidate creation. With no decision file, create only an explicitly pending candidate if the user confirms it; do not imply labels were collected.

- [x] **Step 1: Add failing tests for no-ID legacy input and explicit decisions**

  Add `test_migration_assigns_deterministic_ids_when_source_has_no_id_column`, `test_migration_persists_owner_decisions_for_generated_ids`, and `test_invalid_or_unknown_migration_decision_blocks_candidate`. Assert IDs are stable across repeated previews, source bytes remain unchanged, owner-approved labels are in `Transaction Labels`, and pending rows remain unapproved.

- [x] **Step 2: Run focused migration tests and confirm expected failures**

  Run: `./.venv/bin/python -m pytest tests/test_migration.py tests/test_classification_cli.py -q`
  Expected: FAIL because missing IDs are only preview placeholders and the CLI always passes empty decisions.

- [x] **Step 3: Generate and persist stable row IDs in the candidate only**

  Derive IDs from source fingerprint/sheet/row, reuse valid existing unique IDs, and surface duplicate or malformed pre-existing IDs as blocking issues. Write IDs into the candidate’s Transaction ID column, preserve legacy category values, and keep the selected source untouched.

- [x] **Step 4: Parse and validate owner-authored taxonomy/decision JSON in the CLI**

  Accept the explicit local files, validate every taxonomy and decision reference before `build_migration_candidate`, and ensure errors never print row descriptions, amounts, or raw JSON values. Do not write decision templates containing transaction-level data.

- [x] **Step 5: Verify migration tests and document the input contract**

  Run: `./.venv/bin/python -m pytest tests/test_migration.py tests/test_classification_cli.py -q`
  Expected: PASS; the candidate has deterministic IDs and only explicitly approved valid decisions become labels.

- [x] **Step 6: Commit the migration path**

  ```bash
  git add finance_workflow/migration.py finance_workflow/models.py mpesa_import.py tests/test_migration.py tests/test_classification_cli.py README.md
  git commit -m "fix: preserve stable ids and migration decisions"
  ```

---

### Task 3: Replace placeholder model evaluation and recommendation with measured local behavior

**Files:**

- Modify: `finance_workflow/classification.py`
- Modify: `finance_workflow/models.py` only if `EvaluationReport` moves into shared models
- Test: `tests/test_classification.py`
- Test: `tests/fixtures/classification.py`

**Interfaces:**

- `build_reviewed_dataset(snapshot: WorkbookSnapshot) -> pd.DataFrame` contains only transactions with active taxonomy labels marked exactly `owner-approved`; it never represents missing Purpose as a target class.
- `evaluate_local_classifiers(dataset: pd.DataFrame, *, random_state: int = 42) -> EvaluationReport` performs actual grouped and chronological held-out predictions, reports real per-label precision/recall/F1, coverage, and false-auto-assignment rate, and explicitly reports when data is insufficient for a split.
- `fit_local_classifiers(dataset: pd.DataFrame, *, random_state: int = 42) -> ModelBundle | None` fits only labeled examples locally in memory.
- `recommend_classification(description, *, taxonomy, aliases, model, policy) -> ClassificationAssignment` uses the fitted estimators; when confidence, class support, calibration, or policy evidence is insufficient it returns `pending` with a reason. Model auto-assignment remains subject to `model_auto_assign_allowed` for the exact facet/class.

- [x] **Step 1: Write failing synthetic evaluation/inference tests**

  Add `test_unlabeled_rows_are_excluded_from_training_targets`, `test_grouped_and_chronological_metrics_use_held_out_predictions`, `test_metrics_match_known_synthetic_predictions`, and `test_recommendation_uses_model_and_abstains_when_uncertain`. Assert no identical normalized group crosses grouped train/test sets, report metrics are computed rather than constant zeros, and a deliberately separable synthetic example yields its expected suggestion.

- [x] **Step 2: Run focused classifier tests and confirm the placeholder behavior fails them**

  Run: `./.venv/bin/python -m pytest tests/test_classification.py -q`
  Expected: FAIL because current report flags derive from column presence, metrics are constant, missing labels become `__absent__`, and recommendation does not invoke the estimator.

- [x] **Step 3: Filter training rows and implement leakage-safe evaluation**

  Filter to owner-approved labels with valid active Purpose leaves. Build group-disjoint and chronological holdouts; do not claim either metric when the synthetic or real selected dataset cannot support it. Compute metrics from predicted vs held-out labels and retain privacy-minimized report fields only.

- [x] **Step 4: Use fitted estimators for suggestions and gated model assignment**

  Return the fitted Purpose/Tag predictions, confidence/evidence, and abstention rationale. For class-specific automatic status, require the measured evaluation risk and support to pass `ClassifierPolicy`; otherwise return a pending suggestion. Keep rule matching and model suggestions distinguishable.

- [x] **Step 5: Run classifier and label-contract tests**

  Run: `./.venv/bin/python -m pytest tests/test_classification.py tests/test_labels.py -q`
  Expected: PASS; only approved labels train the model, metrics come from held-out predictions, and default-off policy never auto-approves a model result.

- [x] **Step 6: Commit measured local classification behavior**

  ```bash
  git add finance_workflow/classification.py tests/test_classification.py tests/fixtures/classification.py
  git commit -m "fix: evaluate and apply local classifier evidence"
  ```

---

### Task 4: Connect the Shiny import review to validated Python decisions and joined labels

**Files:**

- Modify: `R/modules/import_review.R`
- Modify: `R/modules/classification.R`
- Modify: `R/modules/dashboard.R`
- Modify: `R/modules/python_bridge.R`
- Modify: `R/app.R`
- Test: `R/tests/testthat/test-classification-review.R`
- Test: `R/tests/testthat/test-python-bridge.R`
- Test: `R/tests/testthat/test-reviewed-edits.R`

**Interfaces:**

- Add `python_resolve_import_decisions(preview, decisions, python_path = NULL, repo_root = NULL)` in `import_review.R`; convert R decisions to Python `ImportDecision` values, invoke `resolve_import_decisions`, and retain the resolved Python preview for guarded apply.
- Extend `read_finance_snapshot` to return plain R lists for taxonomy nodes, merchants, aliases, labels, and transaction review rows joined by stable transaction ID. The review row carries source traceability and readable Purpose/Flow/Tag/Merchant, assignment method/status, plus pending/exception state; missing joins stay visibly unassigned.
- `classification_review_complete(preview)` is true only when each non-skipped new import proposal has an owner-approved active Purpose choice; duplicate skip/import choices remain explicit.

- [x] **Step 1: Add failing R tests for choice population, row joining, and decision staging**

  Test `classification_review_rows` with approved labels and a missing-label row, verify the hierarchy path/tags/merchant and source location join correctly, and verify every `ImportDecision` reaches the Python resolver bridge. Test that missing/pending Purpose or unresolved duplicate cannot pass `classification_review_complete`.

- [x] **Step 2: Run targeted R tests and confirm the current placeholders fail**

  Run: `Rscript -e 'testthat::test_file("R/tests/testthat/test-classification-review.R"); testthat::test_file("R/tests/testthat/test-python-bridge.R"); testthat::test_file("R/tests/testthat/test-reviewed-edits.R")'`
  Expected: FAIL on unjoined classification values, absent decision bridge, and static/unpopulated choice controls.

- [x] **Step 3: Extend typed snapshot and import-decision bridges**

  Convert only plain scalar/list values between Python and R. Populate active Purpose-leaf, Flow, Tag, and Merchant controls from the current snapshot. Stage explicit row decisions through Python validation; never approve in R alone.

- [x] **Step 4: Render and resolve row-level review without bypassing existing safeguards**

  Render each staged proposal with its current suggestion/evidence and editable classification controls; include explicit per-row duplicate decisions. Resolve decisions into the staged Python preview and require the existing final Apply confirmation. Clear staged decisions after success or any source/taxonomy fingerprint change.

- [x] **Step 5: Run all R review/bridge regression tests**

  Run: `Rscript -e 'testthat::test_dir("R/tests/testthat")'`
  Expected: PASS; the app can populate choices, display joined classifications, resolve a row, and still blocks incomplete or stale previews.

- [x] **Step 6: Commit the Shiny decision workflow**

  ```bash
  git add R/modules/import_review.R R/modules/classification.R R/modules/dashboard.R R/modules/python_bridge.R R/app.R R/tests/testthat/test-classification-review.R R/tests/testthat/test-python-bridge.R R/tests/testthat/test-reviewed-edits.R
  git commit -m "fix: connect Shiny review to validated import decisions"
  ```

---

### Task 5: Make Flow semantics and K-means features explicit; return correct cluster members

**Files:**

- Modify: `finance_workflow/analytics.py`
- Modify: `finance_workflow/models.py`
- Modify: `R/modules/dashboard.R`
- Test: `tests/test_classification_analytics.py`
- Test: `tests/fixtures/analytics.py`
- Test: `R/tests/testthat/test-classification-analytics.R`

**Interfaces:**

- Change `build_food_share(snapshot, *, period, food_purpose_ids, flow_mapping: Mapping[str, str]) -> FoodShareReport`; mapping keys are exactly `expense`, `income`, `transfer`, and `refund`, values are owner-defined active Flow IDs. Missing/ambiguous mappings set `suppressed_reason` and return no shares instead of guessing from literal IDs. For rows without approved Flow, infer only income/expense when exactly one corresponding ledger amount is populated; never infer transfer/refund, and suppress if the remaining rows cannot be safely classified.
- Change `discover_clusters(snapshot, *, period, n_clusters, random_state=42, feature_mode="text_merchant") -> ClusterReport`; valid feature modes are `text_merchant` (normalized local text/merchant features) and `spending_pattern` (those features plus explicitly scaled numeric spending features). Pass `random_state` to K-means and retain it with the selected feature mode/count in the report.
- `ClusterReport` stores period, selected cluster count, random seed, selected feature mode, diagnostics, aggregate-only descriptors, and the in-memory source fingerprint needed to reject stale drill-downs; it stores no transaction text or row IDs.
- `cluster_members(snapshot, report, cluster_id) -> tuple[LedgerTransaction, ...]` deterministically reconstructs the same feature pipeline/model from `report.period`, `chosen_cluster_count`, `random_state`, and `feature_mode`, then returns only rows assigned to that cluster. Reject invalid cluster IDs, a changed source fingerprint, and suppressed reports.

- [x] **Step 1: Add failing custom-Flow and cluster-membership tests**

  Add `test_food_share_uses_owner_defined_flow_ids`, `test_food_share_suppresses_missing_or_conflicting_flow_mapping`, `test_cluster_members_filters_period_and_requested_cluster`, `test_cluster_fit_uses_random_state`, and `test_cluster_modes_use_the_declared_features`. Assert noncanonical synthetic Flow IDs work, missing semantics do not produce shares, returned rows match the requested period/cluster, the configured seed reaches K-means, the default mode includes normalized text/merchant features, and `ClusterReport` serialization contains no transaction IDs/descriptions.

- [x] **Step 2: Run focused analytics tests and confirm the hard-coded/membership gaps**

  Run: `./.venv/bin/python -m pytest tests/test_classification_analytics.py -q`
  Expected: FAIL because the current implementation recognizes hard-coded Flow IDs and returns every row as a cluster member.

- [x] **Step 3: Require explicit semantic Flow mapping for Food shares**

  Resolve each transaction's approved Flow link through the passed mapping; exclude income/transfers, separate refunds, preserve unknown-purpose expenses in all-expense denominators, and suppress the report when the mapping cannot classify cash-flow semantics safely.

- [x] **Step 4: Reproduce cluster membership from report parameters**

  Extract one deterministic feature/fit helper used by both `discover_clusters` and `cluster_members`. Use normalized text/merchant features by default; add scaled spending columns only in explicit `spending_pattern` mode. Pass and store the requested seed and fit parameters, keep cluster IDs provisional/ephemeral, and do not add member IDs to serialized reports, logs, or workbook data.

- [x] **Step 5: Run analytics Python and R tests**

  Run: `./.venv/bin/python -m pytest tests/test_classification_analytics.py -q`
  Run: `Rscript -e 'testthat::test_file("R/tests/testthat/test-classification-analytics.R")'`
  Expected: PASS; Food shares use caller-provided semantics and drill-downs contain only members of the requested cluster.

- [x] **Step 6: Commit the analytics contract fix**

  ```bash
  git add finance_workflow/analytics.py finance_workflow/models.py tests/test_classification_analytics.py tests/fixtures/analytics.py R/modules/dashboard.R R/tests/testthat/test-classification-analytics.R
  git commit -m "fix: honor flow mappings and cluster membership"
  ```

---

### Task 6: Replace static analytics UI text with actual validated local reports

**Files:**
- Modify: `R/modules/dashboard.R`
- Modify: `R/modules/python_bridge.R`
- Modify: `R/app.R`
- Test: `R/tests/testthat/test-classification-analytics.R`
- Test: `R/tests/testthat/test-dashboard.R`

**Interfaces:**
- Add bridge helpers to request `build_food_share` and `discover_clusters` from the current Python snapshot using the selected period, active Food subtree IDs, explicit Flow mapping, and fixed cluster seed; return plain aggregate lists only.
- `dashboard_food_share_summary(report)` displays gross amount/count shares, classified-only share, count/amount coverage, and excluded income/transfer/refund values with denominator labels.
- `dashboard_cluster_summary(report)` displays provisional state, period, chosen cluster count, diagnostics, and suppression reason; member rows are requested only after deliberate local drill-down.
- The Shiny analytics controls select a concrete year-month, one active Purpose node whose active descendants define the Food numerator, four distinct active Flow nodes for `expense`/`income`/`transfer`/`refund`, cluster count, and feature mode. No semantic ID is inferred from its display text. Until required selections are valid, show a safe “mapping required” state.

- [x] **Step 1: Add failing R tests for actual report bridge outputs and displayed values**

  Extend analytics tests to verify required values and exclusions survive conversion, denominator labels are explicit, missing/duplicate Flow selections disable Food shares, and no description/transaction ID/source row enters aggregate summaries. Verify cluster selection controls pass the selected period, `k`, and feature mode.

- [x] **Step 2: Run targeted tests and confirm only placeholder panels exist**

  Run: `Rscript -e 'testthat::test_file("R/tests/testthat/test-classification-analytics.R"); testthat::test_file("R/tests/testthat/test-dashboard.R")'`
  Expected: FAIL because `R/app.R` currently renders fixed explanatory strings.

- [x] **Step 3: Bridge real validated aggregate results and replace placeholders**

  Request Python reports from the selected workbook snapshot using the selected year-month, active Purpose subtree, and four distinct Flow IDs. Provide selectors for cluster count and the two declared feature modes. Display returned values and a deliberate per-cluster drill-down table by calling `cluster_members`; if mappings/data are insufficient, show the Python safe suppression reason. Never infer Flow meaning from ID/display text, synthesize a Food result, or name clusters semantically.

- [x] **Step 4: Run R analytics and full R test suites**

  Run: `Rscript -e 'testthat::test_dir("R/tests/testthat")'`
  Expected: PASS; Food and cluster panels are backed by real Python aggregate APIs and remain privacy-minimized.

- [x] **Step 5: Commit the live analytics panels**

  ```bash
  git add R/modules/dashboard.R R/modules/python_bridge.R R/app.R R/tests/testthat/test-classification-analytics.R R/tests/testthat/test-dashboard.R
  git commit -m "feat: display validated local spending analytics"
  ```

---

### Task 7: Run the complete synthetic integration gate and update workflow guidance

**Files:**
- Modify: `finance_workflow/operations.py` for final-audit fail-closed corrections and the default legacy Category fallback on taxonomy-reviewed imports
- Modify: `finance_workflow/migration.py` to make migrated taxonomy/label/alias tables appendable and retain category vocabulary validation
- Modify: `finance_workflow/classification.py` and `finance_workflow/analytics.py` to reject approved Purpose links with inactive/invalid ancestry and ambiguous analytic links
- Modify: `R/modules/classification.R`, `R/modules/import_review.R`, and `R/app.R` to pass Shiny values as taxonomy IDs and normalize optional blank selections
- Modify: `README.md` for the final import/migration behavior
- Test: `tests/test_workbook_operations.py`, `tests/test_migration.py`, `tests/test_classification.py`, and `tests/test_classification_analytics.py`
- Test: `R/tests/testthat/test-classification-review.R` and `R/tests/testthat/test-reviewed-edits.R`
- Test: existing `tests/` and `R/tests/testthat/` suites

- [x] **Step 1: Run the complete Python suite**

  Run: `./.venv/bin/python -m pytest -q`
  Expected: PASS with no use of personal workbook/statement inputs.

- [x] **Step 2: Run the complete R suite**

  Run: `Rscript -e 'testthat::test_dir("R/tests/testthat")'`
  Expected: PASS; no test depends on personal workbook contents.

- [x] **Step 3: Check diff hygiene and synthetic-only test scope**

  Run: `git diff --check` and inspect changed paths with `git status --short`.
  Expected: no whitespace errors; changes are limited to planned workflow code/tests/docs, and any pre-existing untracked files remain untouched.

- [x] **Step 4: Perform a final read-only contract audit**

  Confirm exact write-set filtering; invalid assignment fail-closed behavior; labels and merchant aliases survive a round trip; migration IDs and appendable classification tables are deterministic/usable; evaluation uses actual held-out predictions and active Purpose ancestry; R controls submit IDs and optional blanks remain absent; approved Purpose resolves the legacy-category gap without guessing; Flow IDs are caller-defined; invalid/ambiguous Purpose links do not enter analytics; and cluster members are period/cluster-filtered. Reproduce and correct every Important-or-higher finding from the independent review. Do not run against or modify the personal workbook.

---

## Spec Coverage Self-Check

- Guarded apply, taxonomy validation, label persistence, and merchant rule persistence: Task 1.
- Stable IDs, reversible candidate, owner-supplied taxonomy and decisions: Task 2.
- Approved-only training, grouped/chronological evaluation, measured risk and abstention: Task 3.
- Joined label display and per-row Shiny decision/apply path: Task 4.
- Explicit Flow semantics, Food share denominators, and cluster membership: Task 5.
- Declared clustering features and deterministic `random_state`: Task 5.
- Real Shiny Food/K-means report panels: Task 6.
- Synthetic-only full-suite, privacy, and preservation gate: Task 7.
- Existing safeguards and product boundaries are repeated in Global Constraints and remain mandatory in every task.

## Execution Handoff

Implement natively with one task per focused test cycle, since the tasks share typed contracts and the guarded writer, while the user explicitly selected OpenClaw coding instead of Copilot. Complete Tasks 1–3 before connecting the UI, then Tasks 4–6, and finish with Task 7. Do not begin implementation until the user has reviewed this corrective plan.
