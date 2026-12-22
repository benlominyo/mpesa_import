# Classification entry: type to create, label the existing ledger

Status: proposed, 2026-12-22. Extends `2026-12-19-hierarchical-ledger-categorization-design.md` (label model, approval rules) and `2026-12-20-local-typescript-sqlite-review-design.md` (web app, API, SQLite index). Where this document is silent, those two apply.

## Problem

The owner cannot classify anything in the web app. Three causes, in order of impact:

1. **The vocabulary is empty and nothing can add to it.** Purpose, Flow, Tags and Merchant are pick-only `<select>` controls fed by the workbook's Taxonomy and Merchants tables. The active `finance.xlsx` has no Taxonomy rows and no Merchants. Neither the web app, the R app, nor the API can create one; only the migration CLI (from a hand-written JSON file) or a manual Excel edit can.
2. **Only new import rows can be labelled.** The classification form exists only on the import review page. No API or domain operation changes the labels of a row already in the ledger.
3. **There is nothing for the model to learn from.** The classifier trains only on owner-approved labels. With no vocabulary and no way to label existing rows, it never gets examples, so it never suggests anything.

## Decisions

### D1. Type to choose, or type to create

Every classification field becomes a searchable combobox. Typing filters the existing entries by case-insensitive substring. When no existing entry matches the typed text exactly (case-insensitive, trimmed), the list ends with **Create "‹text›"**.

- Purpose accepts a path. `Food > Groceries` (also `›`) creates each missing level under the previous one and reuses any level that already exists. `/` is not a separator, so a name such as `Airtime/Data` stays one name.
- Flow and Tags are flat, as the label rules already require.
- Tags stay multi-valued: each pick becomes a removable chip.
- Creating stages a **draft entry**. Nothing is written until the owner applies the change that uses it. A draft can be removed before apply.

### D2. Drafts travel with the change and are written in the same atomic write

A draft is `{id, dimension, display_name, parent_id}` with dimension `purpose | flow | tag | merchant`. The browser makes the ID: `<dimension>-<32 lowercase hex>` from `crypto.randomUUID()`. It is an opaque nonce. The server validates it and every other draft field.

Drafts are sent with import decisions and with ledger label changes. They are appended to the Taxonomy or Merchants table in the **same guarded write** as the labels, so a preview's taxonomy fingerprint stays valid while the owner creates entries mid-review. Every existing safeguard stays: fingerprint, writer lock, backup, temporary workbook, round-trip validation, atomic replace.

Every staged draft is written, used or not. The check step reports how many will be created.

Server validation of drafts. Each failure is an issue with this code, and blocks apply:

| Code | Rule |
|---|---|
| `invalid_new_id` | ID does not match `^(purpose\|flow\|tag\|merchant)-[0-9a-f]{32}$`, or its prefix differs from its dimension |
| `id_exists` | ID is already in the workbook, or is repeated in the request |
| `invalid_name` | After trimming: empty, over 120 characters, contains a control character, or starts with `=`, `+`, `-` or `@` (openpyxl writes a leading `=` as a formula) |
| `duplicate_name` | Same dimension, same parent, same case-folded name as an existing entry (active or not) or another draft |
| `unknown_parent` | Purpose parent is neither an active Purpose node nor a Purpose draft in this request |
| `hierarchy_not_allowed` | Flow, Tag or Merchant draft has a parent |
| `parent_has_labels` | Purpose parent is an existing node that already has a Purpose label. Adding a child would make it a non-leaf and invalidate those labels, and with them every later write. |
| `too_many_new_entries` | More than 200 drafts |

Rename, move and retire are out of scope. They stay in Excel for now; a later Categories page can add them.

### D3. Label the existing ledger through one change endpoint

`POST /api/v1/ledger/changes`, with `mode: "check" | "apply"`, carries:

- `source_fingerprint` and `taxonomy_fingerprint`
- `new_entries` (drafts)
- `label_changes`

`check` validates and writes nothing. `apply` runs the same validation, then does the guarded write, then refreshes the SQLite index the same way import apply does. The endpoint is stateless. The browser holds the pending change, and the fingerprints catch a stale one.

The endpoint is named for the ledger, not for labels. The R-retirement work will add `field_edits` (Date, Description, Income, Expenses) to the same request, so the web app replaces `editor.R` without a second write path.

A label change is `{transaction_id, purpose_leaf_id, flow_id, tag_ids, merchant_id}`:

- **Purpose is required**, the same rule as imports.
- The change **replaces** that transaction's Purpose, Flow and Tag rows in Transaction Labels. A Tag left out is removed.
- New rows are `owner-approved` with method `manual`. Choosing values and pressing Apply is the explicit approval event.
- `merchant_id: null` leaves Merchant unchanged.
- A Merchant is a property of the description, stored as an exact alias. Setting it adds an exact alias for the row's normalized description, or reuses an identical one. If an active alias already maps that description to a different merchant, the change fails with `merchant_alias_conflict`; retargeting an alias stays in Excel.
- Only rows with a real Transaction ID in the workbook can be labelled. Rows without one need the migration first.

### D4. Group identical descriptions; let the model suggest per group

`GET /api/v1/ledger/groups` groups ledger rows by the existing normalized description: lowercase, runs of non-alphanumerics collapsed to a space. This is the same normalization merchant aliases use, so one group is one alias unit.

Each group reports:

- row count, income and expense totals, and first and last date
- its current approved values, or `mixed` when its rows disagree
- a status: `unlabeled`, `partial` or `labeled`
- a pending suggestion, or the reason there is none

Suggestions come from the existing path: approved alias rules first, then the local model refit in memory from approved labels. The groups endpoint fits the model once per request.

Labelling one group labels all of its rows. Grouping is deterministic and works before any model exists. Each approval adds training examples, so later imports and later groups get suggestions sooner. This is how the app "organizes rows together". Clustering stays an analytics discovery view and never labels rows, per the 12-19 spec.

### D5. Web app shape that survives the redesign

- `web/src/components/combobox.ts` is a framework-free, accessible combobox following the WAI-ARIA 1.2 pattern. It has no layout opinion, and the redesign restyles it through CSS classes.
- `web/src/state/taxonomy_drafts.ts` holds the drafts once per page and merges them into the taxonomy the forms read. A draft made in one row is offered in every other row's form on that page.
- `createClassificationForm` keeps its public interface (`element`, `values()`, `setValues()`, `onChange`), so import review and bulk review keep working unchanged.
- A new **Organize** page is registered like the existing pages (`id`, `title`). The redesign's sidebar lists pages, so Organize becomes a sidebar item with no rework.
- The ledger page note points to Organize for labels. Fact edits stay in R until the R-retirement plan.

## Not in scope

- Migrating `Funds Spreadsheet_UNI.xlsx` (3,257 rows, no Transaction IDs) into the active workbook. The existing migration CLI covers it. A web flow for it is a separate plan, and the most valuable source of training data.
- Renaming, moving, retiring or merging taxonomy entries; retargeting merchant aliases.
- Ledger fact edits (R-retirement plan) and visual design (UI redesign plan).
- Model auto-assignment. Suggestions stay pending until the owner applies them.

## Privacy

There are no new logs. Issue messages come from a fixed table keyed by code and never echo descriptions, names or amounts. All fixtures are synthetic.
