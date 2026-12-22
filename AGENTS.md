# OpenClaw project instructions

These instructions apply to coding agents working in this repository. Keep
them aligned with the code and approved design documents; do not assume a
planned component already exists.

## Product and architecture

- This is a local personal-finance ledger and M-Pesa statement import tool.
- Current runtime: Python owns statement parsing, validation, previews, and
  guarded Excel writes. The TypeScript web app (via the local Python API) is
  the only editing surface. The R/Shiny dashboard is read-only analytics and
  binds to `127.0.0.1`.
- `data/workbooks/finance.xlsx` is currently the canonical ledger. Excel stays
  an active part of the product.
- The approved direction is a TypeScript web UI talking to a local Python API,
  with SQLite added and Excel retained. This is planned architecture until the
  relevant approved design and implementation exist. Do not imply it has been
  implemented or silently choose which store wins when they disagree.
- Before changing persistence, document the source of truth, import
  idempotency, Excel import/export or synchronization direction, conflict
  behavior, backup, and recovery. Never add an uncoordinated dual-write path.
- Prefer a small, understandable local application. Keep future commercial
  possibilities in mind through clear interfaces and documentation, but do not
  add cloud hosting, accounts, multi-tenancy, or service-scale infrastructure
  without an approved design.

## Finance data and write safety

- Treat statements, workbook contents, transaction descriptions, amounts,
  merchant names, and screenshots as private. Keep them local and out of Git,
  tool output, public examples, telemetry, and routine logs.
- Tests and examples must use generated or synthetic statements and workbooks.
  Never use a personal statement or `finance.xlsx` as a test fixture.
- Preserve the Python workflow as the sole authority for import validation and
  Excel writes. Do not reimplement its safeguards in TypeScript, R, or an API
  route. Route writes through the shared `finance_workflow` operations.
- Preserve preview-before-apply, explicit owner approval, duplicate decisions,
  fingerprint/staleness checks, writer locks, local backups, temporary
  workbook validation, and atomic replacement. Fail closed when a required
  decision or taxonomy link is missing or invalid.
- Suggestions from rules or models are suggestions, not owner decisions.
  Never convert a model prediction into an approved label or ledger write
  without the explicit approval policy already defined by the project.
- Keep the Excel ledger usable. Do not drop columns, sheets, formulas, or
  workbook behavior as a side effect of a UI, API, or SQLite change.

## Frontend: TypeScript, JavaScript, HTML, and CSS

Apply this section as the web UI is introduced; it does not select a framework
or bundler. Use the choice recorded in the approved design.

- For substantial new screens or visual redesigns, apply the repo-owned
  `frontend-design` skill at `openclaw/skills/frontend-design/SKILL.md` before
  implementation. Keep small bug fixes scoped; a UI fix does not require an
  unrelated redesign.
- Treat TypeScript as the source for application code and compile it to
  browser JavaScript. Do not maintain duplicate hand-edited TypeScript and
  JavaScript implementations.
- Keep UI, API access, and domain decisions separate. The browser calls the
  local Python API; it never opens the workbook or writes SQLite directly.
- Define explicit request/response types for API data. Types improve the
  client, but they do not validate untrusted requests at runtime; the Python
  server must validate every input and selected taxonomy ID.
- Prefer semantic HTML, labelled controls, keyboard-operable interactions,
  visible focus, readable contrast, and responsive layouts. Help text should
  clarify what a field means and what selecting it will do.
- Make forms and menus stable while interacting. Preserve edits across
  validation errors; show clear loading, empty, success, and failure states.
  Do not silently discard unsaved choices.
- Make bulk classification safe and efficient: show the affected row count,
  proposed values, evidence/confidence, and any rows needing manual review;
  allow review before an explicit apply. Keep skip/import decisions visible.
- Do not log transaction descriptions, amounts, API payloads, or secrets in
  the browser console. Avoid storing finance data in browser persistence unless
  an approved design requires it and defines its lifecycle.

## Python backend and local API

- Keep `finance_workflow` as the domain layer. A future HTTP layer should
  translate validated requests into existing domain operations and return
  explicit response models; avoid moving business rules into route handlers.
- Use type hints and clear input/output models. Validate lengths, formats,
  ranges, enum values, taxonomy membership, workbook paths, and state changes
  at the server boundary. Return consistent, actionable errors without
  exposing stack traces, local paths, or private transaction data.
- Keep the service local-only by default: bind to loopback, do not add remote
  upload or telemetry, and apply restrictive browser-origin and mutation
  protections appropriate to the chosen server. Do not treat localhost as a
  reason to skip validation.
- Avoid logging financial row contents. Operational logs should be minimal and
  metadata-only, consistent with the existing privacy contract.
- Do not mandate FastAPI, async routes, Pydantic, or an ORM just because an
  upstream example uses them. Select libraries in the approved design and fit
  them to the existing synchronous workbook operations and local use case.

## SQLite and SQL

- Use SQLite as the selected database when that part of the approved design is
  implemented; Excel remains an active product interface. Resolve ownership
  and synchronization before writing to both.
- Use parameterized SQL for every value. Define primary keys, foreign keys,
  uniqueness and check constraints, and indexes to support actual queries.
- Version and test schema changes as migrations. Keep each data-changing
  operation transactional and make statement imports idempotent so retrying
  cannot silently duplicate transactions.
- Choose and document an exact money representation before creating the
  schema; do not store currency as binary floating-point values. Convert
  explicitly at API and Excel boundaries.
- Backups, migrations, Excel export/import, and recovery must be local and
  reviewable. Never silently overwrite the active workbook or database.

## Implementation and verification

- Read the relevant existing code, tests, and approved design before editing.
  Reuse current contracts and helpers instead of creating a parallel path.
- Prefer small functions, descriptive names, clear module boundaries, and
  focused changes. Explain non-obvious constraints and why they exist; avoid
  comments that merely narrate the next line.
- Add or update synthetic tests for behavior, edge cases, failure paths, and
  privacy-sensitive data flow. Cover API contracts and persistence boundaries
  when those components are introduced.
- Run the focused checks for changed areas, then the applicable Python and R
  suites when the task calls for verification. Report commands and outcomes
  accurately; do not claim unrun checks passed.
- Keep user-facing setup and workflow documentation simple, complete, and
  consistent with what the checked-in application can actually do.

## Source inspiration

This is an OpenClaw/AGENTS.md adaptation, not a Cursor configuration. The
upstream catalog stores Cursor-specific `.mdc` files under `.cursor/rules/`;
its `globs`, `alwaysApply`, and Cursor response-format conventions are not
copied here. The following examples informed the rewritten guidance:

- [Awesome Cursor Rules](https://github.com/PatrickJS/awesome-cursorrules)
  and its [CC0 license](https://github.com/PatrickJS/awesome-cursorrules/blob/main/LICENSE).
- [Clean Code](https://github.com/PatrickJS/awesome-cursorrules/blob/main/rules/clean-code.mdc)
  for naming, modularity, and maintainability.
- [Chrome extension JavaScript/TypeScript](https://github.com/PatrickJS/awesome-cursorrules/blob/main/rules/chrome-extension-dev-js-typescript-cursorrules-pro.mdc)
  for typed messages, boundary checks, and separation of concerns; extension-
  specific APIs and permissions do not apply here.
- [Shopify theme JavaScript/CSS](https://github.com/PatrickJS/awesome-cursorrules/blob/main/rules/shopify-theme-dev-liquid.mdc)
  for transferable semantic HTML and accessibility practices; Shopify/Liquid
  conventions do not apply here.
- [Python FastAPI](https://github.com/PatrickJS/awesome-cursorrules/blob/main/rules/py-fast-api.mdc)
  for typed request/response validation and clear API errors; FastAPI itself
  is not selected by this file.
- [Database practices](https://github.com/PatrickJS/awesome-cursorrules/blob/main/rules/database.mdc)
  for schema constraints, migrations, transactions, and query discipline;
  Prisma/Supabase-specific directions do not apply to SQLite here.
