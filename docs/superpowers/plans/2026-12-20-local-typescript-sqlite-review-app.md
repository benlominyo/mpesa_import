# Local TypeScript and SQLite Review App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use a task-by-task, contract-first workflow. Assign only the bounded tasks marked below to parallel coding agents; OpenClaw owns the integration and final review. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the import/review bottleneck with an accessible local TypeScript web app that uses existing Python finance safeguards, local ML suggestions, safe batch review, SQLite/SQL queries, and keeps Excel fully usable.

**Architecture:** The existing `finance_workflow` package remains authoritative for finance rules and all workbook writes. Ben approved Excel as the canonical ledger and SQLite as a local, rebuildable query index. A synchronous FastAPI/Pydantic local Python API exposes typed contracts; a Vite-built vanilla TypeScript browser app uses semantic HTML/CSS and compiled JavaScript. KES is the working currency, stored in integer minor units.

**Tech Stack:** Python 3, FastAPI + Pydantic, standard-library `sqlite3`, existing pandas/scikit-learn/NumPy classification stack, TypeScript compiled by Vite, HTML/CSS, pytest, Vitest, and Playwright for the critical browser interactions.

**Spec:** `docs/superpowers/specs/2026-12-19-assisted-import-review-design.md`, `docs/superpowers/specs/2026-12-19-hierarchical-ledger-categorization-design.md`, plus the user's 2026-12-20 decisions recorded in the request/conversation. The two checked-in specs are drafts; this plan does not claim they have been owner-approved.

## Global Constraints

- The user selected a TypeScript web frontend, a local Python API, SQLite, and keeping the Excel ledger as an active feature. Ben approved Excel as canonical, SQLite as a rebuildable local query index, FastAPI/Pydantic, Vite + framework-free TypeScript, and KES as the working currency on 2026-12-20.
- Never dual-write or make SQLite authoritative unless the owner changes the approved design.
- Use Vite + framework-free TypeScript, FastAPI with synchronous handlers, Pydantic request/response models, and Python's built-in `sqlite3`.
- Python `finance_workflow` remains the only authority for parsing, taxonomy/assignment validation, duplicate decisions, fingerprints, locks, backups, workbook preservation, and writes. The API must call it; TypeScript, SQL, and route handlers must not reimplement it.
- Keep `127.0.0.1` as the default bind address; reject non-loopback configuration and non-local browser origins for mutation routes. Do not add remote access, cloud APIs, accounts, telemetry, or hosted models.
- Keep statement text, workbook rows, descriptions, merchant names, amounts, screenshots, SQLite files, and previews local and out of Git, logs, CI artifacts, analytics exports, and public examples. Tests use generated or synthetic fixtures only.
- SQLite stores KES as exact integer minor units, never binary floating point; conversion must be explicit and validated at the workbook/API boundaries.
- Every SQL value is parameterized. Schema versions, foreign keys, uniqueness/check constraints, and indexes are explicit. Database refresh is transactional and replaceable from the canonical workbook.
- Never persist statement PDFs, staged preview contents, model artifacts, text vocabularies, or raw diagnostic plots. Keep import preview/decision sessions in memory and invalidate them on server restart or expiry.
- A rule/model output is a suggestion, not owner approval. Model assignment remains disabled as an automatic write/approval path. Explicit row or clearly summarized batch acceptance and a final preview/apply confirmation are required.
- Every new import row requires an owner-approved active Purpose leaf; duplicate candidates require a separate explicit Import/Skip decision. Skipped rows must not be written.
- Preserve the existing CLI and R/Shiny workflow until the new app proves parity. Keep Excel readable/editable, preserve sheets/formulas/tables/validations/charts, and refresh the SQLite index after workbook changes.
- Do not build taxonomy authoring, user accounts, multi-tenancy, cloud deployment, or general budgeting features in this iteration. Taxonomy values remain those already available in the selected workbook and can continue to be maintained through the existing Excel workflow.
- Apply `openclaw/skills/frontend-design/SKILL.md` for the UI work. Use `AGENTS.md` for frontend, API, finance-data, and SQL boundaries. Preserve all pre-existing dirty files; stage only task-owned files.
- The implementation is not complete until OpenClaw verifies every agent-delivered commit against this plan, runs the listed checks, inspects the combined diff, and records any unrun verification honestly.

## Review Focus

- **Browser control stability:** selecting a Purpose/Flow/Merchant/Tag value must not close or reset the control before selection; pin to Playwright `import-review.spec.ts` mouse/keyboard selection and focus-retention assertions (Task 6).
- **Weak or absent training evidence:** suggestions must abstain when there are no owner-approved labels, one class only, sparse support, or poor measured holdout evidence; pin to `test_import_preview_returns_pending_suggestion_or_abstention` (Task 5).
- **Conflicting purpose at one merchant / mixed suggestions in a batch:** bulk acceptance must affect only the explicitly selected rows with the displayed shared value; pin to `test_bulk_decision_only_updates_selected_rows` and a conflicting-merchant fixture (Task 6).
- **Skipped or stale import:** skipped duplicate proposals are omitted, while changed workbook/taxonomy fingerprints or unresolved decisions block apply with the source untouched; pin to API tests `test_import_apply_omits_skipped_proposal` and `test_import_apply_rejects_stale_or_incomplete_preview` (Task 4).
- **Malformed/untrusted local API input and cache failure:** reject invalid IDs, oversized PDF uploads, bad origins, unsafe SQL values, and corrupt/stale SQLite state without leaking row contents or losing a successful Excel write; pin to `test_api_rejects_invalid_mutation_and_origin`, `test_api_errors_do_not_echo_financial_payload`, and `test_cache_refresh_failure_reports_applied_workbook_and_rebuild_required` (Tasks 3–4).

---

## Repository Map and File Responsibilities

- `finance_workflow/operations.py` — current preview/resolve/apply authority; extend only to expose a distinct model/rule suggestion alongside the final explicit assignment.
- `finance_workflow/classification.py` — current owner-approved training-set, evaluation, and local suggestion logic; reuse rather than create a second classifier.
- `finance_workflow/api/` — new local HTTP boundary: request/response schemas, route composition, in-memory preview registry, launch command, and static frontend serving.
- `finance_workflow/sqlite_store.py` — versioned, rebuildable transaction/classification query index, parameterized reads, SQL aggregate queries, and cache consistency checks.
- `tests/test_api/` and `tests/test_sqlite_store.py` — synthetic API, privacy, consistency, and SQLite constraints tests.
- `web/` — source TypeScript, HTML, CSS, Vite configuration, API client, and frontend tests; generated JS/build output is not hand-edited.
- `web/e2e/` — browser tests for stable form/dropdown behavior and import review.
- `docs/sql-learning.md` — short, runnable learning path for SELECT, WHERE, GROUP BY, JOIN, and parameterized queries against the local SQLite schema using synthetic data.
- `docs/quickstart.md`, `docs/cheatsheet.md`, `README.md` — setup, local start/stop, workbook selection, review/apply, SQL learning, and recovery commands; inspect dirty diffs before editing.
- `.gitignore` — keep `local-data/`, SQLite database/journal files, frontend build output, node dependencies, Playwright output, and local uploads out of Git.

## Multi-Agent Execution Protocol

1. **OpenClaw is contract owner and finalizer.** Before coding, freeze the data-ownership decision, API schema, and frontend/backend boundaries in a reviewed spec/OpenAPI artifact. Do not delegate around a missing decision.
2. **One owner per file set.** Backend agent owns Tasks 2–4, the API-only portions of Task 8, and the startup test in Task 9. Frontend agent owns Tasks 5–7 and the analytics UI portion of Task 8 after the API contract is frozen. A docs/SQL agent owns `docs/sql-learning.md` and documentation portions of Task 9. OpenClaw owns Task 1, shared contract decisions, all `.gitignore` edits, final integration, and Task 10. If using VS Code/Antigravity in separate checkouts, each receives only its assigned task and exact file allowlist; agents return proposed ignore patterns in their handoff instead of editing `.gitignore`.
3. **Agents work on isolated branches/worktrees.** No shared mutable checkout and no simultaneous edits to `finance_workflow/operations.py`, OpenAPI output, `web/src/api/types.ts`, README/quickstart, or `.gitignore`. OpenClaw integrates one reviewed commit at a time.
4. **Each handoff must include:** task number; exact files changed; commit hash; commands run and captured pass/fail output; concise design choices; known gaps; and confirmation that no workbook, statement, local DB, or real transaction data was opened or added.
5. **Stop on contract mismatch.** An agent must not invent a field, endpoint, schema column, or approval rule. If implementation needs a contract change, stop and return the proposed change for OpenClaw to reconcile before continuing.
6. **No drive-by cleanup.** Agents do not reformat neighboring files, upgrade unrelated dependencies, edit pre-existing dirty docs, add cloud services, or make broad API/framework changes. Each task is independently reviewable and commit-sized.
7. **OpenClaw finalizer checks every task, not only the final app:** inspect each commit/diff; run focused Python, R compatibility, TypeScript, and browser suites; run the full applicable synthetic suites; inspect local-only and Git-ignore behavior; verify Excel preservation through generated workbook fixtures; check docs/links and `git diff --check`; and report any environment/browser checks that could not run.

## Task 1: Freeze the architecture and cross-agent contracts

**Files:**
- Create: `docs/superpowers/specs/2026-12-20-local-typescript-sqlite-review-design.md`
- Create: `finance_workflow/api/openapi.json` (or source it from FastAPI at build time and save a generated, checked contract—choose one path and document it)
- Create: `web/src/api/types.ts` (generated from the frozen OpenAPI schema; do not hand-maintain a second divergent contract)

**Interfaces:**
- Consumes: current specs, repo `AGENTS.md`, existing Python preview/apply/model functions, and the decisions in this plan.
- Produces: an owner-reviewed storage policy, endpoint/DTO contract, error envelope, local security requirements, UI workflow states, and agent file ownership map. Downstream tasks must match it exactly.

- [x] **Step 1: Write the design contract before delegating code.** Include the selected decisions, canonical ledger policy, cache rebuild/recovery behavior, endpoints and DTOs below, non-goals, privacy, review/apply flow, and the import-review interaction sketch.
- [x] **Step 2: Resolve the store-ownership gate with Ben.** Ben approved Excel as canonical and SQLite as a disposable/rebuildable indexed read model on 2026-12-20.
- [x] **Step 3: Freeze framework defaults and currency.** Ben approved synchronous FastAPI/Pydantic, built-in `sqlite3`, Vite + framework-free TypeScript, same-origin production serving with Vite's fixed loopback dev proxy, and KES working currency on 2026-12-20.
- [x] **Step 4: Obtain review of the exact API contract and UI sketch, then freeze and publish them.** Ben approved the endpoint/DTO meanings and interaction sketch on 2026-12-20; the OpenAPI contract and generated TypeScript are frozen for downstream tasks.

**Contract v1 endpoints:**
- `GET /api/v1/health` → `{status: "ok", api_version: string, workbook_loaded: boolean}` (no local path in response).
- `GET /api/v1/workbook/status` → `{ready: boolean, fingerprint: string | null, taxonomy_fingerprint: string | null, transaction_count: number, cache_status: "current" | "stale" | "missing"}`.
- `POST /api/v1/workbook/refresh` → refresh canonical workbook snapshot and rebuild SQLite index; return counts/fingerprints only.
- `GET /api/v1/transactions?page=&page_size=&period=&review_status=&q=` → `{items: TransactionRow[], page: number, page_size: number, total: number}`; cap page size at 100 and whitelist query fields.
- `GET /api/v1/taxonomy` → active Purpose tree plus active Flow, Tag, Merchant choices and stable IDs.
- `POST /api/v1/imports/preview` (multipart PDF upload, 25 MiB maximum) → `{preview_id, expires_at, rows, duplicates, issue_codes, source_fingerprint, taxonomy_fingerprint}`; delete temporary upload after parsing.
- `GET /api/v1/imports/{preview_id}` → staged decisions and proposed rows only while the in-memory preview exists.
- `PUT /api/v1/imports/{preview_id}/decisions` → validate and stage explicit row-level or explicitly selected batch decisions via `resolve_import_decisions`; do not write Excel/SQLite.
- `POST /api/v1/imports/{preview_id}/apply` with `{confirmed: true}` → call `apply_preview`, then refresh the SQLite read model; report workbook-apply and cache-refresh status separately.
- `GET /api/v1/analytics/monthly?period=` → SQL-derived totals/classification counts plus the existing Python food-share/cluster measures; expose coverage and suppressed-reason fields, not raw plots or local paths.
- Errors use `{code: string, message: string}` with a safe user-facing message; no stack trace, input echo, or absolute local path.

`TransactionRow` contains only `transaction_id`, `period`, `date_iso`, `description`, nullable `income_minor`/`expense_minor`, readable `purpose_path`, `flow`, `merchant`, `tag_names[]`, `review_status`, `assignment_method`, and `exception_reason`. `ImportRow` contains an opaque row/transaction ID, display-safe proposed transaction fields, a nullable `suggestion` object (`purpose_leaf_id`, `flow_id`, `tag_ids[]`, `merchant_id`, method, rationale, confidence, per-facet support/evaluation evidence, and `pending: true`), a nullable explicit `decision`, and duplicate evidence/state. `TaxonomyResponse` separates `purpose_tree`, `flow_choices`, `tag_choices`, and `merchant_choices`. `DecisionRequest` carries a list of `{transaction_id, purpose_leaf_id, flow_id, tag_ids[], merchant_id, owner_approved, duplicate_decision}` and the source/taxonomy fingerprints the UI reviewed.

## Task 2: Add the versioned SQLite query index

**Files:**
- Create: `finance_workflow/sqlite_store.py`
- Create: `tests/test_sqlite_store.py`
- Modify: `requirements.txt` only if the accepted API framework needs runtime dependencies; SQLite itself uses the standard library.

**Interfaces:**
- Consumes: `WorkbookSnapshot`, `LedgerTransaction`, `TaxonomyNode`, `Merchant`, `MerchantAlias`, and `TransactionLabel` from current domain models.
- Produces: `initialize_database(path) -> None`, `refresh_from_snapshot(path, snapshot) -> CacheRefreshResult`, `cache_status(path, fingerprint, taxonomy_fingerprint) -> Literal["current", "stale", "missing"]`, `query_transactions(path, filters) -> TransactionPage(items, page, page_size, total)`, and `query_monthly_sql(path, period) -> MonthlySqlSummary(period, income_minor, expense_minor, transaction_count, classified_count, unclassified_count)`.

- [ ] **Step 1: Write failing schema/constraint tests.** Cover migrations, primary/foreign keys, unique taxonomy IDs, valid dimensions/review states, many-to-many tags, supported period filters, query parameterization against quote-like search text, and exact integer minor-unit conversion.
- [ ] **Step 2: Run `pytest tests/test_sqlite_store.py -q` and verify expected failures.**
- [ ] **Step 3: Implement migrations and transactional refresh.** Use `schema_migrations(version, applied_at)`, singleton `workbook_state(fingerprint, taxonomy_fingerprint, refreshed_at)`, `transactions(transaction_id PRIMARY KEY, period, date_iso, description, legacy_category, income_minor, expense_minor, balance_minor, source_sheet, source_row)`, `taxonomy_nodes(label_id PRIMARY KEY, dimension, parent_id, display_name, active)`, `merchants(merchant_id PRIMARY KEY, display_name, active)`, `merchant_aliases(alias_id PRIMARY KEY, merchant_id REFERENCES merchants, normalized_pattern, match_type, active)`, and `transaction_labels(transaction_id REFERENCES transactions, dimension, label_id REFERENCES taxonomy_nodes, assignment_method, review_status, PRIMARY KEY(transaction_id, dimension, label_id))`; store money as nullable integer minor units; index `(period, date_iso)`, `transaction_labels(transaction_id, dimension)`, and alias lookup fields. Add dimension/status/match-type checks and set foreign keys on every connection; never use `executescript` with untrusted values.
- [ ] **Step 4: Make the DB path local-only and rebuildable.** Default to `local-data/finance.sqlite3`, create directories with restrictive permissions where supported, ignore DB/WAL/SHM files, never add transaction fixtures to Git, and rebuild/replace the cache only after verifying the workbook snapshot.
- [ ] **Step 5: Implement parameterized paginated reads and concise SQL aggregates.** Whitelist sort/filter columns; do not interpolate user strings as SQL identifiers. Compare monthly counts/sums to Python aggregate results on synthetic snapshots.
- [ ] **Step 6: Run `pytest tests/test_sqlite_store.py -q` and verify all assertions pass; commit only Task 2 files.**

## Task 3: Implement the loopback-only Python API and import session boundary

**Files:**
- Create: `finance_workflow/api/__init__.py`
- Create: `finance_workflow/api/app.py`
- Create: `finance_workflow/api/schemas.py`
- Create: `finance_workflow/api/services.py`
- Create: `finance_workflow/api/previews.py`
- Create: `finance_workflow/api/__main__.py`
- Create: `tests/test_api/test_health_and_security.py`
- Create: `tests/test_api/test_transactions_and_taxonomy.py`
- Create: `tests/test_api/test_import_review.py`
- Modify: `requirements.txt`

**Interfaces:**
- Consumes: SQLite query/read interfaces from Task 2; domain `read_snapshot`, `preview_import`, `resolve_import_decisions`, `apply_preview`, `build_food_share`, and `discover_clusters`.
- Produces: OpenAPI contract from Task 1; synchronous local service; `PreviewRegistry.create/get/resolve/apply` that binds decisions to workbook and taxonomy fingerprints, expires previews after 30 minutes or process restart, and permits only one concurrent apply attempt per preview ID.

- [ ] **Step 1: Write failing route tests with synthetic workbooks and PDFs.** Include `test_api_rejects_invalid_mutation_and_origin`, `test_api_errors_do_not_echo_financial_payload`, `test_import_apply_omits_skipped_proposal`, `test_import_apply_rejects_stale_or_incomplete_preview`, and `test_cache_refresh_failure_reports_applied_workbook_and_rebuild_required`. Pin exact response fields/error envelope, loopback host/origin restrictions for mutations, invalid taxonomy IDs, unknown preview IDs, incomplete decisions, stale workbook/taxonomy, duplicate Skip, no absolute-path echo, no body echo, and streaming PDF size limit.
- [ ] **Step 2: Run `pytest tests/test_api -q` and verify the expected failures.**
- [ ] **Step 3: Define Pydantic v1 API models matching Task 1 DTOs.** Preserve the distinction between a `suggestion`, a `decision`, and a `duplicate_decision`; use `preview_id` as an opaque ID, never a file path.
- [ ] **Step 4: Implement synchronous routes as adapters only.** All validation/application behavior stays in `finance_workflow`; API catches known domain errors and maps them to safe codes without logging descriptions, amounts, payloads, or exception locals.
- [ ] **Step 5: Implement multipart PDF handling.** Read upload chunks with a cumulative byte limit and stop once the 25 MiB maximum is crossed; spool only an accepted upload to a private temporary file, parse with the current parser, hash uploaded bytes, and delete the temporary file in `finally`; do not persist the PDF or its path.
- [ ] **Step 6: Implement bounded in-memory previews.** Store only the required preview, staged decisions, expiry, PDF digest, and source/taxonomy fingerprints; drop on expiration/process restart. Recheck both workbook and taxonomy fingerprints immediately before apply. Use a per-preview lock and consumed/apply state to prevent concurrent or repeated apply attempts.
- [ ] **Step 7: On confirmed apply, call the existing `apply_preview` once.** If workbook apply succeeds but SQLite refresh fails, report `workbook_applied: true, cache_status: "rebuild_required"`; do not suggest retrying apply. Block further mutations until refresh succeeds.
- [ ] **Step 8: Add `python -m finance_workflow.api --workbook PATH --host 127.0.0.1 --port 8765`.** Reject non-loopback hosts. Production serves built `web/dist` from the API's own origin; Vite dev server proxies only `/api` to fixed loopback. Do not enable wildcard CORS.
- [ ] **Step 9: Run `pytest tests/test_api -q` and relevant existing operation tests; verify all assertions pass and commit only Task 3 files.**

## Task 4: Separate preview suggestions from explicit import decisions

**Files:**
- Modify: `finance_workflow/models.py`
- Modify: `finance_workflow/operations.py`
- Modify: `finance_workflow/classification.py` only if the existing `recommend_classification` output needs an additive, explicit suggestion model
- Modify: `finance_workflow/api/schemas.py` and `finance_workflow/api/services.py` (API agent owns these after schema coordination)
- Create: `tests/test_import_suggestions.py`
- Modify: `tests/test_workbook_operations.py` only for new integration assertions

**Interfaces:**
- Consumes: existing approved-label training, grouped/temporal evaluation, `fit_local_classifiers`, `recommend_classification`, and `ClassifierPolicy`.
- Produces: an additive `ClassificationSuggestion(purpose_leaf_id, flow_id, tag_ids, merchant_id, assignment_method, confidence, rationale, support_by_facet, evaluation_by_facet)` and `RowProposal.suggestion: ClassificationSuggestion | None`; the existing `classification` field remains the final validated assignment. `preview_import(..., include_suggestions: bool = True)` fits one in-memory model per preview from owner-approved labels only, adds unambiguous approved-alias evidence and model suggestion/abstention separately, and never treats the merchant alias as a Purpose. No suggestion sets `owner_approved` or bypasses a required Purpose decision.

- [ ] **Step 1: Write failing synthetic tests.** Include `test_import_preview_returns_pending_suggestion_or_abstention` for no approved data, one-class data, unseen text, sparse class, ambiguous alias, and supported Purpose/Tags. Assert suggestions are pending, evidence/rationale is present, and training excludes pending/legacy/migration labels.
- [ ] **Step 2: Run `pytest tests/test_import_suggestions.py -q` and verify the expected failures.**
- [ ] **Step 3: Add the distinct `ClassificationSuggestion`/`RowProposal.suggestion` fields without changing the confirmed apply contract.** Rule/model evidence stays display-only until the owner explicitly accepts or corrects it; call the recommender with `ClassifierPolicy(allow_model_auto_assign=False)` regardless of any persisted auto-assignment configuration for this UI, so even a previously passing model policy cannot approve a new model suggestion in this iteration.
- [ ] **Step 4: Fit once per staged preview, not once per row.** Keep model/vectorizer in memory only, use only valid `owner-approved` examples, expose support/method/rationale as safe evidence, and abstain when current quality/support policy does not permit a recommendation.
- [ ] **Step 5: Ensure `resolve_import_decisions` is the only path that turns accepted values into the explicit owner-approved assignment.** Revalidate taxonomy membership and Purpose-leaf constraints server-side.
- [ ] **Step 6: Run `pytest tests/test_import_suggestions.py tests/test_classification.py tests/test_workbook_operations.py -q`; verify all assertions pass and commit only Task 4 files.**

## Task 5: Build the TypeScript client foundation and typed API layer

**Files:**
- Create: `web/package.json`
- Create: `web/package-lock.json`
- Create: `web/tsconfig.json`
- Create: `web/vite.config.ts`
- Create: `web/index.html`
- Create: `web/src/main.ts`
- Create: `web/src/api/client.ts`
- Create: `web/src/api/types.ts` (generated from Task 1 contract)
- Create: `web/src/state/app_state.ts`
- Create: `web/src/styles.css`
- Create: `web/src/components/help_disclosure.ts`
- Create: `web/tests/api_client.test.ts`

**Interfaces:**
- Consumes: frozen OpenAPI DTOs from Task 1 and API behavior from Task 3.
- Produces: typed `apiClient.health/status/transactions/taxonomy/createPreview/getPreview/saveDecisions/apply/monthlyAnalytics`; explicit `ApiProblem` failures; transient in-memory app state only.

- [ ] **Step 1: Add unit tests for URL resolution, request serialization, error parsing, and no-body logging.** API responses must be typed from generated OpenAPI types; do not store transaction data in localStorage/sessionStorage/indexedDB.
- [ ] **Step 2: Run `npm ci && npm run test:unit` and verify the expected client failures.**
- [ ] **Step 3: Scaffold Vite vanilla TypeScript, build output to `web/dist`, and use same-origin `/api/v1` in production.** Add `dev`, `build`, `typecheck`, `generate:api-types`, `test:unit`, and `test:e2e` scripts. Configure the dev proxy only for loopback API use; pin tool versions and commit the lockfile.
- [ ] **Step 4: Implement the typed API client and centralized safe error mapping.** Do not log response bodies or query values.
- [ ] **Step 5: Add app shell, navigation, focus-visible styles, responsive layout, and reusable help disclosure.** Help controls are real buttons with `aria-expanded` and `aria-controls`; field explanations remain available to keyboard and screen-reader users.
- [ ] **Step 6: Run `npm run test:unit && npm run build`; verify pass and commit only Task 5 files.**

## Task 6: Implement ledger and transaction-classification review screens

**Files:**
- Create: `web/src/features/ledger/ledger_page.ts`
- Create: `web/src/features/ledger/ledger_table.ts`
- Create: `web/src/features/review/classification_form.ts`
- Create: `web/src/features/review/review_state.ts`
- Create: `web/tests/classification_form.test.ts`
- Modify: `web/src/main.ts`
- Modify: `web/src/styles.css`
- Create: `web/e2e/review-controls.spec.ts`

**Interfaces:**
- Consumes: `TransactionRow`, `TaxonomyTree`, and paginated list API types from Task 1.
- Produces: stable row editing state keyed by transaction/preview ID; `buildImportDecision(rowId, fieldValues, explicitlyApproved) -> ImportDecision`; no direct database or workbook access.

- [ ] **Step 1: Write failing tests for field semantics and stable selection.** Use synthetic labels. Verify Purpose only permits active leaves, Flow/Tags/Merchant options are separate, Tags allow multiple values, help text matches the meanings below, and choosing an option does not reset other edits.
- [ ] **Step 2: Implement a 25-row paginated/searchable ledger and keep focused control DOM nodes stable.** Do not replace the entire table on each keystroke/change; preserve unsubmitted row values across validation/API errors.
- [ ] **Step 3: Implement Purpose tree/leaf control, optional Flow select, multi-select Tags, and Merchant select from active taxonomy IDs.** Each control has persistent label/help: Purpose = why the transaction happened and choose a leaf; Flow = how money moved; Merchant = seller/payee, not purpose; Tags = optional context, not a replacement for Purpose.
- [ ] **Step 4: Show current assignment, review status, method, model/rule evidence, confidence/support, and abstention reason in separate read-only suggestion UI.** A visual suggestion must not appear pre-approved or selected as a final decision.
- [ ] **Step 5: Preserve keyboard operation, visible focus, contrast, semantic table structure, narrow-screen behavior, loading/empty/error/success states, and validation-error recovery.** Use native controls unless the design review justifies a tested accessible alternative.
- [ ] **Step 6: Run `npm run test:unit` and `npm run test:e2e -- review-controls.spec.ts`; in Playwright select each native control by mouse and keyboard, assert its value remains selected and other dirty fields persist; verify all assertions pass and commit only Task 6 files.**

## Task 7: Implement end-to-end import, ML suggestions, batch review, and safe Apply

**Files:**
- Create: `web/src/features/import/import_page.ts`
- Create: `web/src/features/import/import_table.ts`
- Create: `web/src/features/import/bulk_review.ts`
- Create: `web/src/features/import/apply_confirmation.ts`
- Create: `web/tests/bulk_review.test.ts`
- Create: `web/e2e/import-review.spec.ts`
- Modify: `web/src/main.ts`
- Modify: `web/src/styles.css`

**Interfaces:**
- Consumes: API preview/decision/apply types and distinct suggestion object from Tasks 1, 3, and 4.
- Produces: `ImportReviewState` with per-row explicit choices, selected row IDs, duplicate decisions, dirty state, current preview ID/fingerprints, and terminal success/stale/expired states.

- [ ] **Step 1: Write failing state tests.** Include `test_bulk_decision_only_updates_selected_rows`; pin initial rows unresolved, suggestion kept separate from decision, accept/correct sets explicit approval, duplicate choices are independent, stale/expired clears Apply eligibility, only selected rows receive a batch change, and conflicting-merchant rows are not treated as one common-purpose group.
- [ ] **Step 2: Add local PDF selection and preview staging.** Display file name/size only as needed; send bytes to loopback API; do not retain PDF bytes in browser state after request completion.
- [ ] **Step 3: Render a paginated review table with filter controls** for unresolved, suggested, abstained, conflicts, duplicate candidates, Purpose/Flow/Tags/Merchant; show method and concise why/evidence without implying a score guarantees correctness.
- [ ] **Step 4: Add explicit individual and batch acceptance.** Batch command first shows exact selected-row count and proposed values; user confirms the batch decision; update only those selected row IDs. Never bulk-approve mixed values or conflicting-merchant groups under one action.
- [ ] **Step 5: Require per-duplicate Import or Skip.** Show duplicate evidence and explicit choice; visually mark skipped rows and exclude them from the final write set.
- [ ] **Step 6: Require a complete-preview screen and a separate final Apply confirmation.** Show included/skipped counts, unresolved blockers, proposed Purpose/Flow/Tags/Merchant and model/rule/manual counts. Apply remains disabled unless all required decisions are valid and the preview is current.
- [ ] **Step 7: On stale preview, expiry, partial network failure, or process restart, preserve safe edits where possible but block apply and explain how to refresh/review again.** If Apply response is lost, refresh workbook status; never automatically retry a possibly successful write.
- [ ] **Step 8: Run `npm run test:unit && npm run test:e2e -- import-review.spec.ts` and the synthetic API import suite.** Verify model suggestion acceptance is explicit, Skip omits the row, mixed batch changes only selected rows, and stale preview cannot write; commit only Task 7 files.

## Task 8: Add SQL-backed analytics and a learning path

**Files:**
- Create: `web/src/features/analytics/analytics_page.ts`
- Create: `web/tests/analytics_page.test.ts`
- Create: `docs/sql-learning.md`
- Modify: `web/src/main.ts`
- Modify: `web/src/styles.css`
- Modify: `finance_workflow/api/services.py` and `finance_workflow/sqlite_store.py` only through the backend task owner

**Interfaces:**
- Consumes: `MonthlySqlSummary`, existing `FoodShareReport` and `ClusterReport` DTOs.
- Produces: period totals/classification coverage and existing locally calculated food-share/cluster summaries; no cluster becomes a label or training signal.

- [ ] **Step 1: Define synthetic query examples in `docs/sql-learning.md`.** Include SELECT/WHERE, GROUP BY with totals/counts, and JOIN across transactions/taxonomy/transaction_labels; explain integer minor units and review status. Every command targets a synthetic database or a copy with generated data, never a live workbook-derived DB.
- [ ] **Step 2: Add route/query tests comparing SQL monthly counts and totals with Python snapshot aggregates on synthetic data.** Check empty months, unclassified rows, transfers/refunds, and unsupported periods.
- [ ] **Step 3: Render Analytics page with period picker, totals, review coverage, food-share denominators/suppression, and exploratory cluster summary.** Label the source/method and distinguish all-purchases share from classified-only share.
- [ ] **Step 4: Run Python aggregate tests, `npm run test:unit`, and `npm run build`; verify the rendered data includes no row-level financial details unless user explicitly opens the local ledger view; commit only Task 8 files.**

## Task 9: Package the app locally and preserve current workflows

**Files:**
- Modify: `README.md`
- Modify: `docs/quickstart.md` (inspect the existing diff first; preserve unrelated edits)
- Modify: `docs/cheatsheet.md` (inspect the existing diff first; preserve unrelated edits)
- Create: `tests/test_api/test_static_app_and_startup.py`
- Modify only if needed: `R/app.R` or existing R tests (no removal or behavior change without separate approval)

OpenClaw integrates the required `.gitignore` patterns after reviewing the backend, frontend, and packaging handoffs; implementation agents do not edit that shared file.

**Interfaces:**
- Consumes: local launch command, health/status endpoints, API static serving, cache refresh/rebuild flow, and SQL learning path.
- Produces: one documented start/stop path for the TypeScript app, one documented recovery path for stale/corrupt SQLite, Excel lock/stale preview guidance, and a statement that the R/Shiny workflow remains available.

- [ ] **Step 1: Document Python and Node prerequisites and exact install/build/start commands.** No shell script may bind to `0.0.0.0`; state that production app is served from the API's loopback origin.
- [ ] **Step 2: Document select-workbook/startup behavior, PDF review/apply workflow, model suggestion versus approval, SQL learning tutorial, cache rebuild, and safe stop/recovery.** Keep privacy warning concise and concrete.
- [ ] **Step 3: Add static-serving/startup tests and prove app assets resolve without weakening API origin/bind checks.**
- [ ] **Step 4: Verify legacy R and CLI test suites remain unchanged/pass; preserve `.gitignore` coverage for personal workbooks and add local DB/node artifacts.**
- [ ] **Step 5: Run doc link checks, focused startup test, `git diff --check`; commit only docs/startup ignore changes.**

## Task 10: OpenClaw integration and finalization gate

**Files:**
- Review all files from Tasks 1–9; change a task-owned file only to repair a confirmed plan defect, with a focused regression test.
- Update checkboxes in this plan as tasks are accepted; do not mark agent-reported work done without inspecting it.

**Interfaces:**
- Consumes: reviewed agent commits, task evidence, owner-approved architecture contract, current working tree, generated test fixtures.
- Produces: verified integrated implementation, plan completion markers, and a concise final report with commands/results and any remaining gap.

- [ ] **Step 1: Inspect each agent commit and reject unrelated files, generated personal data, weakened approval rules, contract drift, overlapping ownership, or unverifiable claims.** Request one bounded correction with a regression test rather than rewriting broad agent code.
- [ ] **Step 2: Run focused suites:** `pytest tests/test_sqlite_store.py tests/test_api tests/test_import_suggestions.py tests/test_workbook_operations.py -q`; `Rscript -e 'testthat::test_dir("R/tests/testthat")'`; `cd web && npm ci && npm run test:unit && npm run build && npm run test:e2e`.
- [ ] **Step 3: Run the complete applicable synthetic Python test suite:** `pytest -q`. Inspect failures against the base branch and report any unrelated pre-existing failure separately; do not conceal or casually patch it.
- [ ] **Step 4: Verify Excel preservation using generated fixtures** with formulas, tables, validation, styles, charts, taxonomy, and linked labels; verify cancel/stale/duplicate-skip/cache-failure paths leave authoritative workbook bytes unchanged unless a successful explicit Apply occurred.
- [ ] **Step 5: Inspect local exposure and privacy.** Confirm loopback-only startup, rejected hostile Origin/Host mutation requests, no wildcard CORS, no remote calls, no financial payload logging, no transaction data in browser persistence, and ignored local DB/uploads/build artifacts.
- [ ] **Step 6: Verify both UI routes:** existing R/Shiny remains usable; new TypeScript app can refresh, browse, edit/review, preview, accept suggestions individually or in an explicitly confirmed batch, choose duplicate Import/Skip, apply safely, inspect analytics, and recover from stale preview/cache states.
- [ ] **Step 7: Run `git diff --check`, inspect the final full diff and status, confirm pre-existing dirty files are preserved, and report the exact verification evidence.** Do not claim completion for a task whose gate or evidence is missing.

## Rollout / stop conditions

- No implementation agent starts Tasks 2–9 until Task 1's design/ownership gate is accepted.
- Do not replace or edit the source workbook during development. New migration or owner taxonomy curation remains an explicitly separate workflow; tests use synthetic workbooks only.
- Keep the R dashboard as a fallback at first release. Removing or deprecating it requires separate approval after feature parity is demonstrated.
- If a task discovers a required domain behavior not present in current Python operations—especially a missing Purpose/duplicate safety check—stop that task, add a small contract-backed domain task and regression assertion, then resume after review.
- If Excel and SQLite fingerprints disagree, Excel wins under the proposed design; mark the cache stale and rebuild it. Never reconcile by overwriting Excel from SQLite.
- If Ben selects SQLite as canonical instead, this plan is not ready to execute: revise Task 2 schema ownership, workbook synchronization/import/export, conflict resolution, backup/recovery, migration, and all apply flows before coding.
