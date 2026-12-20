# Hierarchical, Multi-Label Ledger Categorization Design

**Status:** Draft for owner review. This document specifies the next categorization iteration; it does not authorize product-code changes, workbook migration, dependency installation, or writes to financial files.

## Intent

Replace the ledger's one-cell, one-category model with an owner-controlled way to describe *what kind of money movement occurred, who it involved, why it happened, and which additional contexts apply*. Use supervised learning to reduce repeat work from reviewed labels, show a navigable label tree and evidence in R/Shiny, and make the same taxonomy and assignments inspectable/editable in Excel. Use clustering to discover patterns, not to invent semantic labels. On future imports, established, well-supported criteria should preassign rows; only novel, ambiguous, conflicting, or weakly supported rows should require a per-row human decision.

This design preserves the existing final import review and explicit apply confirmation. “Auto-assigned” means a transaction that matches a previously approved criterion is assigned in the preview without a new row-level decision; it does not mean an import may write without the existing whole-preview confirmation, lock, fingerprint, backup, and workbook-validation checks.

## Current-state evidence and critical diagnosis

The local review was read-only. No transaction descriptions, amounts, raw statement content, or workbook hashes are copied into this document.

- The named source, **data/workbooks/Funds Spreadsheet_UNI.xlsx**, contains 3,257 description-bearing transaction rows across 27 month/year sheets. Of these, 37 have no category value. It uses 15 legacy category strings; support ranges from one example to 985, with three labels represented by fewer than five examples.
- After case/whitespace normalization, 73 repeated exact description groups have more than one legacy category. This may reflect genuinely different purposes at the same seller, old inconsistent decisions, or a description that is too generic; it is evidence to review, not proof that any one assignment is wrong.
- The labels mix unlike concepts and levels. **Income** describes money flow, **Food/Groceries** can describe an overlapping parent and leaf, while examples such as **Boxing** and **School** describe an activity, institution, or purpose. A single flat choice cannot show the common parent, distinguish the seller from the reason for spending, or express multiple valid contexts. The vocabulary is also imbalanced and contains gaps, so training a classifier directly against every legacy value would reproduce its contradictions and underrepresented classes.
- The specified workbook is not the documented **data/workbooks/finance.xlsx** canonical workbook; the latter is the repository's blank template. The specified file's header is **Date (MM,DD,YY)** rather than the exact **Date** required by **finance_workflow/schema.py**, and its sheets include year-qualified names rather than the month-only destinations currently produced by **preview_import**. The shipped reader/import path therefore does not support this named workbook as-is.
- The named workbook has existing formulas, tables, data validation, conditional formatting, and charts. Its layout must not be rewritten or simplified without proving those features survive. The original must remain intact during any future migration.
- Python currently owns workbook reads/writes through **openpyxl**; categories are one string, suggestions are owner-approved exact/prefix rules, and **R/app.R** offers one category filter and a text import preview. There is no hierarchy, many-to-many tag representation, merchant registry, or ML dependency in **requirements.txt**. R/Shiny calls the shared Python package through **reticulate**.

These facts make relabeling and source-workbook compatibility prerequisites to safe ML automation. The prior category strings are useful migration clues, but are not ground-truth labels for a new taxonomy.

## Goals

- Define a small, navigable, owner-approved taxonomy with separate dimensions rather than making Category carry every meaning.
- Allow one transaction to have a hierarchical purpose and zero or more independent tags; keep merchant identity separate from purpose.
- Provide a one-time, reversible assisted recategorization path for the named workbook, including group-level review for consistent recurring merchant patterns and row-level review for conflicts.
- Use reviewed local assignments as supervised training labels. Auto-assign only when an owner-approved deterministic criterion matches, or when a model prediction passes a conservative, measured generalization gate.
- Keep human review focused on rows outside established criteria: unseen or ambiguous merchants, category/tag disagreement, out-of-taxonomy predictions, sparse classes, conflicting evidence, or poor model support.
- In R/Shiny, let Ben drill down the purpose tree, inspect all tags and merchant context for a transaction, see why a recommendation was made, and review exceptions.
- In Excel, expose the taxonomy, merchant aliases, and transaction-label links in readable tables with constrained values and month-level summaries.
- Report monthly food spending as a transparent aggregation of approved labels, and provide K-means group exploration as a separate discovery view.
- Keep all transaction processing and ML local, retain the shared Python writer and current safety checks, and keep tests/plots/fixtures synthetic.

## Non-goals

- Sending workbook or statement data to cloud APIs, hosted models, telemetry, or a remote notebook.
- Treating an unlabeled cluster as Food, School, or any other meaning without human naming/approval.
- Learning from unapproved legacy labels as if they were correct, from synthetic fixtures, or by indiscriminately concatenating workbook backups and statement copies.
- Automatically adding, renaming, merging, or retiring taxonomy labels without owner approval.
- Silent workbook writes, bypassing preview/apply protections, or replacing the source workbook during installation.
- Reworking PDF password support, unrelated transaction editing, money-pulse behavior, or general-purpose budgeting features.

## Approaches considered

1. **Rules and taxonomy only.** Give every transaction a purpose path, merchant, and tags, then use owner-approved aliases/rules. It is predictable and explainable and should be the first fallback for small or sparse classes, but it will not generalize to new descriptions without manual rule maintenance.
2. **Supervised, hierarchical and multi-label assistance (recommended).** First curate the taxonomy and some reviewed examples; use approved merchant rules plus a local text classifier to predict the purpose leaf and independent tags. Keep the taxonomy hierarchy visible and enforce valid parent/child paths. This directly learns from the owner's decisions and can reduce repeat classification, while abstention protects uncertain rows.
3. **Unsupervised clustering first.** Cluster transaction text/features and ask the owner to name groups. This can surface recurring patterns and inconsistent legacy groups, but clusters do not carry semantic labels and cannot safely resolve the import blocker by themselves. Keep it as an exploratory companion, not the primary categorizer.

The user's requested decision-tree-like experience is the **navigation and explanation structure**: browse Purpose → parent → leaf, then view merchant and tags. It does not require a literal decision-tree classifier. Sparse, high-cardinality transaction descriptions are better served initially by approved exact/alias rules and a measured text-classification baseline; a shallow tree can be compared offline if it adds useful explanations.

## Proposed data and label model

The owner approves the names and parent/child relationships before they become active. The initial proposal separates:

- **Flow:** income, expense, transfer/refund or other cash-flow direction. Derive the basic direction from existing Income/Expenses fields where possible; do not use Income as a purpose label.
- **Purpose:** one approved leaf in a hierarchy for a transaction to count as fully classified, with ancestors derived from the taxonomy. Example shape only: **Food → Groceries**; the owner decides actual wording and whether a legacy concept belongs under that path. Historical migration may retain a transaction with Purpose pending/unclassified, but that state must be explicit, visible in the review queue, and excluded from fully-classified counts. A new import row with no approved Purpose cannot be silently applied; it must be resolved in review before Apply.
- **Merchant:** a normalized seller/payee entity distinct from the purpose. Store owner-approved aliases to connect variable statement descriptions to a merchant. A merchant may support multiple purposes; merchant identity alone is not sufficient when evidence is mixed.
- **Tags:** zero or more independent, owner-approved context labels. Do not infer a fixed vocabulary of personal contexts; add only tags the owner actually wants to analyze.

Keep transaction facts and source traceability in the existing month-sheet ledger. Add a stable transaction ID and a new structured classification representation rather than overwriting old Category values. The migrated workbook should preserve each original category in a legacy/audit field. Add readable Taxonomy and Merchant Aliases tables, and a normalized Transaction Labels table linking transaction ID to dimension/label ID, assignment method, and review state. Purpose has one approved leaf per fully classified transaction; historical pending/unclassified states are allowed as described above; Tags permit multiple link rows. Human-readable label paths accompany stable IDs in views so Excel/R users need not reason with IDs alone. The taxonomy table records parent ID, dimension, display label, and active/retired status. The owner-approved alias table records normalized match pattern, merchant ID, match type, and active status.

The Python package remains the only workbook reader/writer. Use **pandas** DataFrames for typed normalization, training-set assembly, grouping, and reporting; use **openpyxl** for controlled workbook edits and preservation checks. Do not use pandas.to_excel to rewrite the workbook because it would bypass the existing preservation contract for formulas, tables, styles, validations, and charts.

## Recommendation and auto-assignment behavior

1. Normalize statement description text locally, retaining the original description for audit. Remove only clearly volatile tokens (for example known receipt/reference formats) after tests show they are not part of merchant identity; never log the normalized text.
2. Apply exact owner-approved merchant aliases/rules first. A single valid rule match may fill merchant and the approved facets it explicitly covers. Conflicting rules or a merchant mapped to more than one purpose without an adequate disambiguating signal must abstain.
3. Train separate supervised outputs from owner-reviewed rows: a single purpose-leaf classifier and multi-label tag predictions. Use word/character TF-IDF features and a simple scikit-learn linear baseline; derive the ancestor path from the approved leaf. Do not use dates, amounts, balances, receipt numbers, or row positions as category-prediction features. Amounts remain available to analytics, not semantic classification.
4. Treat model scores as evidence, not truth. Use chronological and merchant/normalized-description-grouped validation so near-duplicate rows cannot appear in both train and test. Report performance separately for recurring/known merchants and unseen merchants; compare with approved rules and majority-label baselines. Measure per-label precision/recall, macro-F1, coverage versus abstention, and false auto-assignment rate. Calibration and thresholds must be evaluated per facet/class; a raw predicted probability alone is not a guarantee.
5. A model output may be auto-assigned only when that facet has enough reviewed examples, its held-out evaluation meets the agreed precision/risk gate, the predicted taxonomy path is valid, and the prediction is unambiguous. Until those gates pass, keep that facet in the exception queue. Sparse or unsupported tags remain unset/reviewed; the system must not invent tags to appear complete.
6. For an import, rows meeting established criteria are preassigned without per-row clicks. Every unresolved required facet—including a missing Purpose leaf—must be resolved in the exception queue before the statement can be applied. Existing historical pending rows may remain in the migrated ledger and remain visibly unclassified; that migration state does not grant the same exemption to new import rows. The complete preview still requires explicit batch Apply and existing fingerprint, writer-lock, backup, post-write validation, and atomic-replacement protections. Duplicate candidates remain deterministic and human-reviewed; they are not an ML classification problem. If import/skip choices are exposed in the new review UI, a skipped row must be omitted from the write set.
7. Only an explicitly owner-approved assignment enters the training set or creates an approved reusable alias/rule. A suggestion, a pending Excel edit, preview, or K-means result does not train on or persist a decision. The Transaction Labels review state defaults to `pending`; an explicit accept/correct action in R/Shiny or setting a validated `owner-approved` state in the Excel table is the approval event. Invalid or missing review states fail closed to pending. Refit in memory from approved workbook labels for now; do not persist a fitted model or text vocabulary by default.

Because the current labels are uneven and contradictory, the migration must bootstrap reviewed targets rather than immediately train on the old Category column. Group recurring, normalized descriptions/merchant candidates and show each group's old-label distribution. Offer bulk acceptance only when the group is internally consistent and its meaning is clear; otherwise require row-level choices. This lets one reviewed merchant rule cover genuine repeats without assuming all purchases at a seller have one purpose.

## K-means and monthly analysis

K-means is an optional local discovery tool over normalized text/merchant features (and carefully scaled numeric spending features only for spending-pattern exploration). Use a fixed random seed, report the chosen cluster count and stability/quality diagnostics, and suppress clustering when a selected month has too few rows for a meaningful result. Cluster IDs are arbitrary and ephemeral; they are not taxonomy IDs, do not train the supervised classifier, do not affect import decisions, and are not called categories. Matplotlib may show local cluster summaries/diagnostics; default evaluation plots and all CI plots use synthetic data.

Calculate the monthly food share from approved Purpose labels, not from K-means. Use the signed direction/amount fields through a documented Flow mapping to derive **gross purchase expense amount** as a positive magnitude for rows classified as Expenses/purchases. Exclude transfers and income from both Food numerator and purchase-expense denominator. Treat refunds/credits separately from gross purchases and show their amount/count separately; only offer a net-of-refunds view when refunds have an explicit owner-approved link/tag or mapping, and label it clearly. Do not infer that an arbitrary credit is a Food refund. If workbook columns cannot safely distinguish expense, income, transfer, and refund under an explicit mapping, disable the share rather than guess.

- Show both **gross Food spend share** (approved Food/descendant purchase expense amount divided by all eligible gross purchase expense amount) and **purchase-count share** (number of eligible purchase expense transactions with approved Food/descendant Purpose divided by all eligible purchase expense transactions). Unknown-purpose expenses remain in the all-expense denominators, not in the Food numerators; show purpose-classification coverage by count and amount beside the shares.
- Also show a clearly named **classified-only share**, using only eligible expenses with approved Purpose in numerator and denominator, so the owner can distinguish “share of all purchases” from “share among classified purchases.” Never present this as the all-purchases share.
- Show excluded transfers/income and separately handled refunds/credits in the report metadata or adjacent summary; do not silently treat them as purchases.
- Use **pandas** groupby/aggregation for month and taxonomy rollups. Use **NumPy** for numeric feature/scoring operations. If a cluster appears more Food-related after owner review, the owner labels it through the normal taxonomy workflow; the cluster itself never means Food.

## R/Shiny and Excel experience

**R/Shiny (primary review surface):**

- Add a taxonomy explorer with expandable purpose parents/leaves and separate Merchant and Tags filters. Selecting a seller shows its approved aliases, linked purposes/tags, group consistency and source-row traceability.
- Add a relabeling workspace with batch/group review for unambiguous recurring patterns and a row-level exception queue for missing, mixed, low-confidence, novel, or conflicting labels. Show the proposed values, method, confidence/evidence summary, and why a row abstained. Permit accepting/correcting multiple tags without forcing one label to erase another.
- Update import preview to show auto-filled established decisions separately from unresolved human decisions. Preserve duplicate review and explicit whole-preview Apply safeguards.
- Add month/year rollups for Food spend/count shares, classification coverage, and a separate exploratory K-means view. Mark exploratory cluster names clearly as provisional.
- Keep the app on **127.0.0.1**; use the shared Python bridge and explicit typed conversions for taxonomy, multi-label decisions, and pandas-derived reports.

**Excel:**

- Provide visible Taxonomy, Merchant Aliases, and Transaction Labels tables plus stable transaction IDs and a readable purpose path on the monthly ledger. Keep legacy labels intact for comparison during migration. Each label link has a validated Review Status defaulting to `pending`; the owner can explicitly set `owner-approved` for a valid taxonomy assignment, which is the approval event for training/rule reuse. Invalid IDs, inactive labels, broken parent paths, or unknown status values stay pending and are surfaced for review.
- Use data validation against the active taxonomy, filterable tables, clear parent/leaf and dimension columns, and month summary tables/charts for Food spend/count shares and coverage. Multiple tags are multiple rows in the link table, not a delimiter-packed single cell.
- Excel edits are ordinary local workbook edits; on next R/Python refresh, validate label IDs and taxonomy relationships. Valid edits remain pending unless the owner explicitly marks them `owner-approved`; invalid/inactive paths or invalid status values become review issues and never train the model. Excel must be closed before a Python/R write; the existing fingerprint/lock workflow detects stale edits.
- Keep Python as the only programmatic writer. Do not add macros or a second R/pandas workbook writer. Workbook rendering and feature preservation must be proven on generated fixtures before enabling real-workbook migration.

## Migration and compatibility

- Do not merge **Funds Spreadsheet_UNI.xlsx** and the blank **finance.xlsx** automatically. Keep the named source untouched; design the migration as a staged preview producing a separate candidate workbook. The owner explicitly selects the candidate as the active workbook after checking its summary. Existing backup copies are not additional training rows.
- Add a schema adapter for supported date-header aliases including the named workbook's **Date (MM,DD,YY)**, parse dates strictly, and map year-qualified month sheets to actual year/month periods. Do not route a 2026 statement into an unrelated month tab because the month name matches. Future missing periods need a new period sheet copied from a validated template; if formula/style/validation/chart preservation is not proven, stop instead of creating a lossy sheet.
- Preserve source sheet/row provenance and original legacy label values in the candidate. Reconcile transaction counts and income/expense totals before presenting migration success. Never use the real workbook as a CI fixture or commit a migrated workbook or a generated transaction-level export.
- The repository currently has no pandas, NumPy, scikit-learn, or Matplotlib declaration in **requirements.txt**. Add compatible dependency floors for Python 3.10+ and use the same repository .venv from R/reticulate. Runtime inference, grouping, and plotting must not download model/data assets or require network access.

## Privacy, safety, and failure behavior

- Read only the explicitly selected workbook/statement. Use reviewed labels from the selected active workbook plus subsequently confirmed owner decisions; exclude synthetic fixtures, unreviewed statement text, and backups/duplicate workbook snapshots from training.
- Fit models and construct text features locally in memory. Do not call hosted AI/embedding services, write model artifacts, export real-data plots, or include transaction text/amounts/merchant names in logs, errors, telemetry, CI output, or committed docs.
- The existing workbook fingerprint, writer lock, backup, temporary-file validation, and atomic replacement remain authoritative. Every review session binds to the source fingerprint and taxonomy version. Any source/taxonomy change after preview invalidates decisions and requires a fresh preview.
- Unknown/inactive label IDs, malformed dates, missing year-period destinations, duplicate conflicts, invalid hierarchy paths, insufficient model evidence, failed preservation checks, open workbook locks, stale previews, or failed reconciliation must stop the write with a privacy-safe explanation.
- Tests and automated benchmarks use synthetic fixtures only. No live workbook inspection is required in CI.

## Scope boundary

This is a project-sized iteration because it changes the label model, workbook schema, classification pipeline, import behavior, R/Shiny UI, Excel experience, and analytics. The implementation plan should decompose it into independently reviewable slices: taxonomy/data contract and safe migration; local supervised baseline and review queue; R/Excel interfaces; monthly/K-means analytics; then end-to-end preservation/privacy validation. Duplicate matching itself, PDF parsing/password support, and unrelated finance features remain unchanged.

## Decisions for owner review

- The taxonomy examples in this document are shapes, not final categories. The owner must approve the actual purpose tree, merchant conventions, and optional tags before they become active or train the model.
- The model's auto-assignment precision and minimum evidence gate should be selected from grouped temporal evaluation and reviewed before enabling it. Until then, model outputs stay suggestions and only approved exact rules can auto-fill.
- The named workbook is the migration source candidate; the user chooses whether a validated migrated copy becomes active. No files are merged or replaced automatically.

## References

- MathWorks, [Machine Learning in MATLAB](https://www.mathworks.com/help/stats/machine-learning-in-matlab.html): supervised learning uses labeled responses; unsupervised learning discovers groupings without semantic labels.
- scikit-learn, [Text feature extraction](https://scikit-learn.org/stable/modules/feature_extraction.html#text-feature-extraction), [Clustering](https://scikit-learn.org/stable/modules/clustering.html), and [Probability calibration](https://scikit-learn.org/stable/modules/calibration.html).
- pandas, [Group by: split-apply-combine](https://pandas.pydata.org/docs/user_guide/groupby.html).
- Repository baseline: **finance_workflow/categories.py**, **finance_workflow/schema.py**, **finance_workflow/operations.py**, **R/app.R**, **R/modules/**, **finance_workflow/template.py**, and **docs/2026-11-26-local-finance-workflow.md** (Task 7 and its fail-closed workbook constraints).
