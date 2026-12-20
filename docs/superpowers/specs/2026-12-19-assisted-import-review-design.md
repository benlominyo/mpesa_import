# Assisted Import Review Design

**Status:** Draft for owner review. The hybrid approach below is the recommended assumption because no approach selection was received during the initial review window. No product code is authorized by this draft.

## Intent

Make statement imports usable without weakening the existing preview-and-approval safety model. The CLI and R/Shiny surfaces should let the owner make an explicit category choice for every unresolved row and an explicit import/skip choice for every duplicate candidate. Local machine-learning suggestions may reduce repetitive category work, but must never count as approval or clear a write guard by themselves.

The current shared Python preview already produces row proposals and duplicate candidates; the apply path blocks category and duplicate issues. The current CLI only offers preview plus whole-preview confirmation, and the Shiny import panel only renders a text summary. Neither offers the row-level controls described in the original workflow design. In addition, `apply_preview` checks that duplicate candidates have decisions but currently does not omit proposals whose decision is `skip`; this must be corrected before exposing that choice.

## Goals

- Add explicit row-level category decisions and duplicate import/skip decisions to the supported CLI and R/Shiny review flows.
- Use the workbook's existing valid categories as the output vocabulary and its already-categorized ledger descriptions as local supervised training examples when sufficient data exists.
- Preserve the existing exact/prefix rule behavior wherever rules are supplied; present model output as a separate suggestion with local rationale/evidence. The CLI and R importer currently supply no rules, so adding a rule editor or persistent rule store is out of scope.
- Abstain when training data or prediction evidence is insufficient. The user must still choose a valid category.
- Preserve the full review → explicit row decisions → final whole-preview confirmation → lock/fingerprint check → backup → validation → atomic write sequence.
- Ensure duplicate candidates chosen as “skip” are actually excluded from workbook writes and audit counts.
- Use NumPy for text-vector similarity/score operations and Matplotlib for offline evaluation plots; use an established Python text/classification library rather than implementing a tokenizer or classifier from scratch.
- Keep all statement descriptions, workbook-derived labels, model fitting, suggestions, and review local to the current process. Tests and benchmark fixtures use synthetic data only.

## Non-goals

- Automatically assigning or applying a category, even for a high-confidence model prediction.
- Automatically skipping or importing duplicate candidates.
- Using unsupervised clusters as category decisions or as a write authorization.
- Changing workbook structure, category names, formulas, statement parsing, PDF password handling, month-sheet behavior, dashboard analytics, or unrelated workflow features.
- Sending ledger or statement text to a cloud model/API, persisting transaction text in a model artifact, or exposing it in logs, screenshots, CI output, or committed evaluation plots.
- Treating an ML score as proof of correctness or as a substitute for the owner's final review.

## Constraints

- `data/workbooks/finance.xlsx` remains the canonical local ledger; no live workbook or statement is used for implementation tests or committed benchmarks.
- The Python package remains the sole reader/writer of the workbook; the CLI and R app call its preview and apply APIs.
- All proposed categories must be members of the workbook's validated category vocabulary.
- No write may proceed while a required category or duplicate decision is unresolved, if the preview is stale, if the workbook is open/locked, or if validation fails.
- The CLI remains preview-only unless `--apply` is supplied interactively. Non-interactive apply must continue to fail closed.
- A skipped duplicate must not be written. Other proposals may proceed only after every required row decision is complete and the owner confirms the complete preview.
- Model fitting and predictions run locally and in memory. No fitted model or real-data diagnostics are serialized by default.

## Approaches Considered

1. **Review UI and approved rules only.** Add explicit category and duplicate controls, with the current approved-rule suggestion behavior. This is simplest, predictable, and useful regardless of training-data size, but does not learn recurring patterns from categorized ledger rows.
2. **Hybrid supervised assistance with explicit review (recommended).** Keep the same mandatory controls; add local supervised category suggestions using historical ledger labels, with a data-sufficiency/quality gate and abstention. Use NumPy for vector/similarity calculations, Matplotlib for synthetic/offline validation plots, and a mature text vectorizer/classifier library for text features and model behavior. This improves repeat-import efficiency while preserving ownership of every decision. If evaluation is weak or data is sparse, behavior falls back to approved rules plus manual selection.
3. **Unsupervised discovery first.** Cluster normalized transaction descriptions and visualize recurring groups, then have the owner label clusters or promote patterns to approved rules. NumPy and Matplotlib suit exploration, but a cluster has no category label and therefore cannot resolve the blocking decision without a separate manual discovery/approval pass. This is better as a later analysis tool than the primary import flow.

The recommended hybrid follows the cited distinction: category is a categorical response and known ledger categories are labels, so classification fits the decision task. Clustering is exploratory and can uncover groupings or inconsistent descriptions, but does not infer the meaning of a group. Duplicate handling is not an ML task in this iteration: it remains explicit and evidence-based.

## Proposed behavior

### Category suggestion

- Build training examples from valid, non-empty `(description, category)` pairs in the local workbook snapshot. Do not include receipt numbers, amounts, dates, balances, workbook paths, or other private fields as model features.
- Normalize descriptions consistently, while retaining enough word/character information to distinguish merchant variants. Use an established text feature extractor and a simple interpretable supervised baseline suitable for a small local dataset; avoid neural models and a persisted training pipeline.
- Measure generalization using grouped validation that keeps identical/near-identical normalized merchant descriptions together across folds, to reduce leakage from repeated merchants. Compare against a majority-category baseline and a simple approved-rule baseline.
- Use NumPy to compute/compare similarity and score/margin evidence for abstention. Expose a suggestion only when data sufficiency and locally measured quality criteria pass; otherwise return “manual choice required.” Do not equate a raw score with calibrated correctness.
- Keep Matplotlib in an offline evaluation/diagnostic path using synthetic fixtures by default. Any optional diagnostic on the real local workbook must remain local, opt-in, and non-persistent; it is not required to use the import UI.
- For each unresolved row, display the proposed category, method/rationale, and interpretable nearby labeled examples or rule evidence when available. The category decision must start unresolved and require a row-level user action to accept the suggestion or choose another workbook category.
- Save accepted choices only as the normal ledger category in the confirmed workbook write. Subsequent previews may learn from that ledger label. Do not silently turn one choice into a global merchant rule.

### Duplicate decision

- Keep existing duplicate-candidate evidence deterministic; do not train a duplicate classifier in this iteration.
- Show the candidate evidence and require an explicit per-candidate `import` or `skip` decision.
- Preserve the decision through Python, CLI, and R serialization. Apply must omit skipped proposals, validate the remaining proposals, and record privacy-safe counts consistently.

### Apply contract

- Separate “suggested” from “decided” in the preview model. A suggestion, confidence score, or display default is not a decision.
- Both front ends must pass explicit row decisions to the shared Python apply path. The Python layer is authoritative and rejects missing, invalid, stale, or inconsistent decisions even if the UI claims the preview is ready.
- The final confirmation applies only to the exact displayed preview and decisions. Any workbook change invalidates it using the existing fingerprint check.
- Cancellation, partial review, malformed decisions, low-confidence/no-model output, and non-interactive execution must leave the workbook byte-for-byte unchanged.

## Decisions left to the implementation plan

- Select the exact scikit-learn text vectorizer/classifier baseline and whether `scikit-learn` is a required dependency or an optional ML extra. The choice must be supported by the synthetic benchmark and the small-data fallback.
- Set conservative data-sufficiency and suggestion-abstention criteria from grouped synthetic evaluation, not arbitrary probability thresholds. If a defensible threshold cannot be shown, ship suggestions disabled by default while completing row-level review.
- Define one stable Python data-model representation for suggestion, explicit category choice, and duplicate choice that survives R/reticulate conversion without losing `None`/boolean/string distinctions.
- Decide the smallest offline Matplotlib evaluation artifact format and ensure generated output is ignored/not committed when it may contain local data.

## References

- MathWorks, [Machine Learning in MATLAB](https://www.mathworks.com/help/stats/machine-learning-in-matlab.html): supervised classification learns from known inputs and categorical responses; unsupervised clustering discovers groupings without labeled responses.
- Repository baseline: `docs/2026-11-26-local-finance-workflow.md`, especially Task 7's intended import review and the owner decisions requiring manual category selection and duplicate import/skip choices.
