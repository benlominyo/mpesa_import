# Local TypeScript and SQLite Review App Design

**Status:** Owner-approved design and API/UI contract (2026-12-20). This approval freezes the Task 1 artifacts; it does not itself execute implementation tasks or authorize workbook migration or finance-data writes.

## Intent

Replace the difficult-to-use R/Shiny transaction review experience with a local TypeScript web app backed by the existing Python finance workflow. The app should make Purpose, Flow, Merchant, and Tags understandable, keep selectors usable, and reduce repetitive review of hundreds of rows with local model suggestions and carefully scoped batch actions. Keep Excel as a first-class product interface, use SQLite and SQL for local queries and learning, and make OpenClaw's eventual integration review the release gate for work completed by other coding agents.

## Current-state evidence

- The repository currently runs an R/Shiny dashboard that calls the shared Python package through `reticulate`. The Python package owns workbook reads, preview validation, fingerprints, locks, backups, and guarded Excel writes; R binds to loopback.
- The current import review controls are rendered reactively from `R/app.R`. Purpose, Flow, Merchant, Tags, and duplicate controls are generated for the preview. The user reports that menus disappear when clicked and Tags appear unavailable; this design replaces that surface with stable browser form state rather than patching the controls in isolation.
- `finance_workflow/classification.py` already builds a training dataset from owner-approved labels and includes a local classifier/recommendation interface. `finance_workflow/operations.py::preview_import` currently uses approved merchant rules but does not wire the local classifier into the import preview. The implementation should reuse the current classifier and expose its output only as a distinct suggestion.
- There is no checked-in HTTP API, TypeScript frontend, or SQLite application index yet. `AGENTS.md` identifies Excel as the current canonical ledger and explicitly leaves future ownership/synchronization to an approved design.
- The existing assisted-import and hierarchical-categorization specs remain drafts. They define local-only processing, taxonomy validation, explicit row decisions, duplicate Import/Skip, workbook preservation, and synthetic tests; they do not approve this new store-ownership policy.
- The latest committed project state is `6b1dcbf`; existing uncommitted documentation/instruction changes are not part of this design and must be preserved.

## User decisions and proposed calls

### Confirmed by the user

- Build a TypeScript frontend that talks to a local Python API.
- Add SQLite and SQL to the stack for efficiency and learning.
- Keep the Excel ledger an active feature.
- Include compiled browser JavaScript, HTML, and CSS, with TypeScript as the maintained application source.
- Improve field explanations, working selectors, model-assisted review, and bulk handling so hundreds of transactions do not require one repetitive click each.
- Preserve the owner's authority: a model suggestion is not approval to train or write a label.

### Owner-approved decisions (2026-12-20)

- **Frontend:** Vite + framework-free TypeScript, semantic HTML, and CSS. This directly teaches the requested web fundamentals and avoids introducing a component framework solely for the first screen.
- **API:** synchronous FastAPI + Pydantic request/response models. Existing workbook operations are synchronous, and FastAPI's generated OpenAPI schema provides one checkable contract for the Python/TypeScript boundary.
- **Store ownership:** Excel remains the authoritative ledger; SQLite is a local, rebuildable read/query index. SQLite is refreshed only from a newly read/validated workbook snapshot; approved app changes still pass through Python's guarded Excel operations before the cache is refreshed. A corrupt or stale cache is disposable and is rebuilt from Excel.
- **Local serving:** bind Python to `127.0.0.1:8765`; in production serve the compiled UI from the API's same origin. In development, Vite may proxy only `/api` to the fixed loopback endpoint. Do not enable wildcard CORS or a non-loopback host option.
- **Working currency:** KES. Store amounts as integer minor units, never binary floating point. If multi-currency rows are later supported, every stored amount and API amount must carry a currency code rather than silently coercing values.

The OpenAPI endpoint/DTO contract and the interaction sketch below remain review artifacts until Ben confirms their detailed behavior. Approval of the architecture choices above does not silently approve every endpoint or UI detail.

## Approaches considered

### Store ownership

1. **Excel canonical + SQLite rebuildable query index (recommended).** The workbook remains authoritative and editable. Python refreshes SQLite from a fingerprinted workbook snapshot; app edits go through the existing domain writer and then refresh the index. This has low migration risk and simple recovery, but Excel changes must be refreshed before appearing in SQLite-backed views.
2. **SQLite canonical + Excel import/export.** SQLite enables natural relational transactions and indexing. Excel remains available as a generated/exported ledger, but editing and reconciling workbook changes becomes an explicit import workflow; it is more work and risks conflicting edits during the transition.

### Frontend

1. **Vite + vanilla TypeScript/HTML/CSS (recommended proposal).** Small runtime and direct learning of browser fundamentals. It requires deliberate state modules and stable DOM updates for batch review; browser tests must guard against replacing focused controls.
2. **Vite + React + TypeScript.** Strong component/state conventions and familiar commercial ecosystem for a growing UI, but adds framework concepts/runtime and makes the initial learning path less directly about HTML/CSS/TypeScript.

### API

1. **FastAPI + Pydantic synchronous routes (recommended proposal).** Matches synchronous domain calls and gives request validation/OpenAPI contract generation; adds a small server dependency set.
2. **Flask with explicit schema validation.** Smaller and familiar, but schema validation, OpenAPI generation, and strict TypeScript synchronization require separately selected libraries/conventions.

## Goals

- Provide a complete local review flow for workbook browsing, statement preview, row classification, duplicate review, explicit batch acceptance, final preview/apply, and monthly analytics.
- Keep Purpose, Flow, Merchant, and Tags as separate named concepts; allow multiple Tags, require an active Purpose leaf for an imported row, and show parent paths for a Purpose selection.
- Keep editable controls stable during interaction and API validation; preserve the user's in-progress choices across validation errors.
- Explain fields in place. “Purpose” means why the transaction happened and must resolve to a leaf; “Flow” means how money moved; “Merchant” is the seller/payee and does not imply Purpose; “Tags” are optional additional context.
- Show model/rule suggestions, method, rationale, evidence/support, and abstention separately from final decisions. Suggestions remain pending until explicit row or same-value batch acceptance.
- Make safe review practical at 700+ rows using search, filters, pagination, selection, explicit duplicate choices, and a complete affected-row summary before Apply.
- Make SQL tangible with a synthetic-data learning guide and use parameterized SQLite queries for indexed browsing and monthly rollups.
- Preserve current Excel, CLI, and R/Shiny workflows until feature parity and migration/recovery are demonstrated and reviewed.

## Non-goals

- Cloud hosting, remote access, sync services, accounts, multi-tenancy, telemetry, hosted AI, cloud embeddings, or a SaaS deployment.
- Replacing the Excel ledger without an explicit ownership decision and separate approved migration/export design.
- Automatically approving model output, applying/omitting duplicates by prediction, or learning from unreviewed rows.
- A taxonomy authoring studio, personal budgeting/recommendations, PDF password support, or unrelated workbook editor redesign.
- Removing R/Shiny during initial rollout. It remains the fallback while the web UI is proven.
- Persisting uploaded PDFs, transaction preview sessions, model/vectorizer artifacts, or finance data in browser local/session storage.

## Data ownership, synchronization, and recovery proposal

Under the owner-approved policy, the concrete API/index contract below assumes Excel remains canonical:

1. Python reads the explicitly configured workbook and validates it through existing schema/classification logic.
2. A SQLite database at `local-data/finance.sqlite3` is a local, rebuildable query index of the validated snapshot: transaction identity/provenance, transaction facts required for display/analytics, taxonomy, merchants/aliases, and reviewed label links. The database is not independently editable by the browser.
3. On refresh, compare workbook and taxonomy fingerprints. If either differs from the indexed fingerprints, rebuild/update the index in one SQLite transaction from the new snapshot. Never write SQLite data back over Excel.
4. Every app mutation goes through existing `finance_workflow` preview/resolve/apply functions. Only after a successful workbook apply may the API refresh the SQLite index. If refresh fails after Excel succeeds, return `workbook_applied: true` and `cache_status: "rebuild_required"`; stop further mutations until the cache is rebuilt. Do not encourage retrying the write.
5. Staged previews/decisions live in a bounded in-memory registry for at most 30 minutes, bound to source and taxonomy fingerprints, and expire on server restart. The statement PDF is streamed to a private temporary file only for parse, deleted in `finally`, and never retained. Re-preview is required after expiration or a stale fingerprint.
6. Recovery from a missing/corrupt SQLite file is a local rebuild from the current workbook. Excel backup/lock/temp-validation/atomic-replacement behavior remains authoritative; no independent app backup may replace it.
7. If SQLite is selected as canonical instead, this section and the corresponding OpenAPI/apply operations are rejected and redesigned before implementation. Define the workbook import/export direction, edits/conflicts, backup, migration and recovery first.

## Classification and import behavior

- Build suggestions from the existing reviewed dataset using only valid active taxonomy links with exact `owner-approved` status. Fit at most once per staged preview in memory; no description, amount, date, receipt number, or source row is a semantic model feature other than currently approved description text.
- Existing deterministic alias evidence may suggest Merchant only; merchant identity never implies Purpose. Model suggestions remain pending even if an earlier model policy gate exists. Use an explicit `ClassifierPolicy(allow_model_auto_assign=False)` for this review UI.
- A suggestion includes facet IDs, method, rationale, confidence where available, training support and validation evidence. “No suggestion/manual review required” is a normal state when data is absent/sparse, evidence is weak, examples conflict, or the target is outside the active taxonomy.
- Individual Accept/Correct actions and a batch Accept action are explicit owner decisions. A batch may only apply one exact displayed value to the selected rows; show count and affected rows, and keep conflicting or mixed-value groups separate. Suggestions are not written or added to training before approval plus final Apply.
- Every non-skipped new row must have a valid owner-approved Purpose leaf. Every duplicate candidate separately requires Import or Skip. Skip excludes only that candidate from the write set. The final confirmation is separate and tied to the exact preview/source/taxonomy fingerprints.
- The Python domain layer remains the only place that validates IDs, resolves decisions, checks stale state/locks, creates backup, validates a temporary workbook, and atomically replaces the workbook.

## API and state contract

The accompanying `finance_workflow/api/openapi.json` is the owner-approved, frozen OpenAPI 3.1 contract. It is the single source for `web/src/api/types.ts` generation; no frontend DTO may be hand-maintained separately. The checked-in type file was generated with `openapi-typescript` 7.6.1. Task 5 should pin that version in the web package and add a regeneration script; it must not edit generated types by hand. The selected workbook path is passed when starting the API and is never returned to the browser. Request validation is strict, unknown fields fail, and errors use `{code, message}` without stack traces, private row content, payload echo, or absolute paths.

- `GET /api/v1/health`: API version and whether a workbook is loaded.
- `GET /api/v1/workbook/status`: readiness, fingerprints, transaction count, and SQLite cache status, not the path.
- `POST /api/v1/workbook/refresh`: read/validate workbook and rebuild the index, returning aggregate counts only.
- `GET /api/v1/transactions`: paginated/searchable local ledger rows, `page >= 1`, `page_size` from 1–100, optional `YYYY-MM` period and review-state filters. Query values are parameterized and never logged.
- `GET /api/v1/taxonomy`: active Purpose tree plus separate Flow/Tag/Merchant choices and IDs.
- `POST /api/v1/imports/preview`: multipart PDF up to 25 MiB streamed to a private temp file and immediately deleted after parse; returns an opaque preview ID, rows, suggestion evidence, duplicate evidence, safe issue codes, and both fingerprints.
- `GET /api/v1/imports/{preview_id}`: current in-memory staged preview while unexpired.
- `PUT /api/v1/imports/{preview_id}/decisions`: accepts only explicit IDs/values and reviewed fingerprints; it stages through `resolve_import_decisions` and does not write.
- `POST /api/v1/imports/{preview_id}/apply`: requires `confirmed: true`; calls guarded Python `apply_preview`, then refreshes SQLite. Per-preview apply is one-shot/locked. A stale, incomplete, expired or previously consumed preview is rejected.
- `GET /api/v1/analytics/monthly`: indexed SQL counts/totals plus current local food-share/cluster functions, with coverage and suppression reasons; clusters remain exploratory.
- Production mutation routes accept only loopback Host and the app's exact same-origin Origin. Development permits only the fixed `127.0.0.1:5173` Vite origin. No wildcard CORS. Bind is fixed to `127.0.0.1`.

The machine-readable schemas in `openapi.json` define required vs nullable values, enums, bounds, and error responses. Any store-ownership choice that changes endpoint meaning requires a schema version update before coding begins.

## Multi-agent implementation ownership and handoff

This section is the dispatch map now that Ben has approved the architecture, store-ownership, working-currency decisions, detailed API contract, and interaction sketch on 2026-12-20. OpenClaw keeps the contract stable, integrates one isolated branch/commit at a time, and is the finalizer; VS Code or Antigravity workers do not share a mutable checkout.

- **OpenClaw — Task 1, contract authority, and Task 10:** owns this design, `finance_workflow/api/openapi.json`, generation/acceptance of `web/src/api/types.ts`, integration review, final verification, and final plan markers. Also owns the single `.gitignore` change during integration so backend/frontend/docs workers cannot race or overwrite each other's ignore rules.
- **Backend worker — Tasks 2–4, then backend slice of Task 8:** owns the SQLite store, API package, backend tests, and the narrowly listed domain/model/classification changes. Tasks 2–4 run sequentially in this worker's branch because later tasks extend files created by earlier ones. It consumes the frozen OpenAPI contract and returns the required handoff bundle before integration.
- **Frontend worker — Tasks 5–7, then UI slice of Task 8:** owns `web/` source, tests, and browser tests. Tasks 5–8 run sequentially in this worker's branch because `main.ts` and `styles.css` are shared between screens. `web/src/api/types.ts` is generated/read-only; a contract change must be proposed to OpenClaw rather than edited locally.
- **Docs worker — SQL lesson and documentation slice of Task 9:** owns only `docs/sql-learning.md` and the explicitly assigned README/quickstart/cheatsheet text after inspecting existing diffs. It does not edit `.gitignore`, runtime code, or the frozen schema.

For every task handoff, require: task number; exact changed-file list; commit hash; commands run with pass/fail output; brief choices and any deviations; known gaps; and confirmation that no personal workbook, statement, local database, or real transaction data was opened or committed. Workers must stop and return a proposed contract change if they need a new field, endpoint, persistence rule, or approval behavior. No drive-by cleanup or dependency upgrades. OpenClaw reviews the file allowlist and focused evidence before accepting each commit; it requests a bounded correction when needed instead of silently broadening the worker's task.

**Dependency gates:** Task 2 precedes 3, which precedes 4; Task 5 precedes 6, which precedes 7; Task 7 and backend Tasks 2–4 precede the analytics UI; docs may be written against the approved schema but packaging docs wait until the launch path is stable. No parallel task may edit the same file. In particular, only OpenClaw integrates `.gitignore` edits and only OpenClaw changes or regenerates the contract artifacts after owner approval.

## Frontend design direction

**Design job:** A single local owner needs to scan a large private transaction queue, understand each suggested classification, change it without fighting the controls, and confidently apply only the reviewed rows. The table and pending/suggestion state are more important than decorative dashboard cards.

**Visual tokens (proposed):**

- Ink `#172B36` — main text and compact navigation.
- Canvas `#F3F6F5` — application background.
- Surface `#FFFFFF` — primary table/form surface.
- Rule `#CBD7D6` — dividers and control boundaries.
- Action `#126B63` — primary actions and focused/selected state.
- Stop `#A3292F` — blocking/stale/error state, always paired with text/icon.

Use system UI sans-serif for headings, body, and controls, with `font-variant-numeric: tabular-nums` for amounts. Avoid remote fonts. Use a restrained ledger-first layout: one compact navigation/header, a broad table with sticky headers and readable columns, light separators instead of nested cards, and a bottom review bar only while selections are active. Verify token contrast against WCAG AA during implementation.

**Import review sketch (structure only):**

```text
Finance                         Workbook ready · refreshed locally
Import Review | Ledger | Analytics
────────────────────────────────────────────────────────────────────
Statement [Choose PDF]   84 rows · 19 need review · 7 duplicates
[Search] [Pending ▾] [Suggested ▾] [Duplicate ▾] [Page 1 of 4]
☐ Date       Description       Amount     Purpose       Flow   Merchant
☐ ...                         ...        [Select ▾]    [▾]    [▾]  [?]
   Suggestion: Groceries · 0.82 evidence · Review before applying
...
Selected 12 rows · shared Purpose: Groceries   [Review batch]
────────────────────────────────────────────────────────────────────
Review changes → skipped/included summary → explicit Confirm Apply
```

The implementation may refine the exact layout after inspecting real browser behavior with synthetic data; it must preserve the information hierarchy, no accidental approval, and stable active inputs. Help uses a labelled `?` button that reveals associated inline text with `aria-expanded`/`aria-controls`, not an ephemeral native tooltip. Purpose: “Why the transaction happened; choose an active leaf.” Flow: “How money moved.” Merchant: “Seller or payee; not the reason for purchase.” Tags: “Optional extra context; a transaction may have more than one.”

**Required interaction states:** boot/loading, workbook missing, cache stale/rebuild, empty search, model abstention, taxonomy validation error, partial batch selection, duplicate unresolved, stale preview, expired preview/server restart, API unavailable, Apply blocked, successful apply, and workbook-applied/cache-refresh-needed. Preserve dirty row edits on recoverable validation errors; never preserve an Apply-enabled state after source/taxonomy change or restart.

## Accessibility and privacy

- Use native labelled controls where possible; table rows retain focus and edits during updates. Keyboard operations and visible focus are equal to mouse support. Help/validation text is programmatically associated with inputs. Status uses words/icons and not color alone. At narrow widths, retain date/description/amount/state/action hierarchy instead of shrinking text.
- Avoid custom dropdown overlays unless browser tests prove mouse, keyboard, screen-reader, focus, and blur behavior; stable native `select` controls are the default.
- Browser uses only the API. It cannot access the workbook path except as shown on local startup; it never reads Excel or SQLite directly. Do not persist transaction rows/PDF bytes in browser storage or log API bodies.
- Use synthetic data for examples/mockups/tests. SQLite and temporary uploads are local ignored files. Python logs only operation metadata/counts, not descriptions, amounts, merchants, labels, or uploaded paths.

## SQL learning deliverable

Add `docs/sql-learning.md` after the schema is implemented. It should teach parameterized `SELECT`/`WHERE`, `GROUP BY` with sums/counts, and `JOIN` across `transactions`, `taxonomy_nodes`, and `transaction_labels`. Use generated/synthetic records only. Explain integer minor-unit amounts and `pending` versus `owner-approved`. SQL aggregates must match Python's monthly counts/totals on synthetic fixtures; reporting logic that needs finance-specific distinctions continues to call the existing validated Python analytics functions.

## Approval gate and rollout

Approved by Ben on 2026-12-20:

1. Excel-authoritative + SQLite-rebuildable-index ownership, synchronization and failure recovery.
2. Synchronous FastAPI/Pydantic and Vite + framework-free TypeScript frontend defaults.
3. KES is the working currency; amounts use integer minor units.

Ben also approved on 2026-12-20:

1. OpenAPI endpoint/DTO meanings in `finance_workflow/api/openapi.json` and this spec.
2. The import-review interaction sketch and required UI states in this spec.

The schema is frozen. OpenClaw assigns non-overlapping implementation tasks to coding agents. Agents must not change contracts, write the workbook/SQLite independently, or add cloud services without returning for a contract revision. OpenClaw integrates each bounded change only after inspecting its diff and evidence, runs the plan's synthetic suites, verifies the old R app and Excel behavior remain available, and is the finalizer. Roll out locally alongside R/Shiny; do not remove R until parity and recovery are demonstrated and reviewed.
