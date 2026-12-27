# Delete Saved Terms Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let the owner delete saved Purposes, Flows, Merchants and Tags from the Organize page, and stop saving new ones that no row uses.

**Architecture:** A new domain module lists terms and deletes one through the existing `guarded_workbook_write`. Two API routes expose it. A self-contained Organize component shows the list. Unused new terms are dropped in the web client, because the API deliberately allows a change set that holds only new entries (`test_drafts_only_change_set_writes_drafts`).

**Tech Stack:** Python, openpyxl, FastAPI with Pydantic v1, TypeScript, Vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-27-delete-saved-terms-design.md`

## Global Constraints

- Branch `feat/delete-saved-terms`. No push.
- Synthetic data only. Never open `data/workbooks/finance.xlsx`, and never delete a term from it: that is the owner's to do.
- Leave the owner's API on port 8765 running. It needs a restart to gain the new routes, and only the owner restarts it.
- No term names, descriptions or amounts in logs.
- `finance_workflow/api/openapi.json` is hand-kept. `web/src/api/types.ts` is generated from it with `npm run generate:api-types`.

## Review Focus

1. **Deleting the last row of a table.** The table keeps its header and the workbook still opens. Task 2.
2. **The same ID text in another kind, or a second term with the same name.** Only the chosen term goes. Task 2.
3. **An import adds terms while Organize is already open.** The list must show them without a page reload. Task 4.
4. **The deleted term is chosen in the Organize form.** The form drops it and never sends it. Task 4.
5. **A retired (inactive) sub-category blocks its parent.** It must be listed, or the parent could never be deleted. Task 2.

---

### Task 1: Apply saves only the new terms that rows use

**Files:** `web/src/state/taxonomy_drafts.ts`, `web/src/features/import/import_state.ts`, `web/src/features/organize/organize_state.ts`, `web/src/components/draft_list.ts`, `docs/quickstart.md`. Tests: `taxonomy_drafts`, `import_state`, `organize_state`.

**Interfaces:** Produces `DraftStore.usedBy(ids: Iterable<string | null>): NewEntry[]`: the drafts with those IDs plus their draft ancestors, in creation order.

- [ ] Failing tests:
  - `usedBy` returns a used leaf and its draft parent, and leaves out an unused draft.
  - Import: `stageDecisions` sends a draft used by an approved row. It does not send one that is unused, or used only by a row that is unapproved or left out.
  - Organize: `buildLedgerChange` sends only drafts used by the form values.
- [ ] Implement. Import counts rows with `approved && !leftOut`. The draft list gains the line `Only entries that a row uses are saved.`
- [ ] Update the existing tests that expected an unused draft to be sent. Run the unit suite and typecheck. Commit.

### Task 2: List and delete terms in the domain layer

**Files:** Create `finance_workflow/saved_terms.py` and `tests/test_saved_terms.py`. Modify `finance_workflow/guarded_write.py` and `finance_workflow/label_changes.py`.

**Interfaces:** Produces
- `replace_table_rows(workbook, sheet_name, table_name, headers, *, drop, new_rows=())` in `guarded_write.py`. It is `_replace_label_rows` made general, and `label_changes.py` then calls it. `drop` takes one row's tuple of values.
- `SavedTerm(term_id, dimension, name, active, row_count, has_children)`. `name` is the full path for a Purpose, joined with ` › `.
- `list_saved_terms(snapshot) -> tuple[SavedTerm, ...]`, inactive terms included, sorted by name
- `delete_saved_term(workbook_path, source_fingerprint, dimension, term_id, *, confirmed) -> ApplyResult`, with issue codes `confirmation_required`, `stale_change`, `term_not_found`, `term_has_children`, `workbook_locked`, `unsupported_feature`

Rules:
- `row_count` is the number of distinct transactions with that label. For a Merchant it is the number of rows whose description matches that Merchant and no other, the rule the Ledger page uses.
- `has_children` counts inactive children too.

- [ ] Failing tests: counts, paths and `has_children`. Delete an unused Flow, a used Flow, a Purpose in use, a Tag, and a Merchant with its rules. Also the parent, stale, unknown, locked and unconfirmed cases, the last row of a table, and the same ID in another kind. Each refusal leaves the file bytes unchanged. Each success leaves a backup and leaves every transaction as it was.
- [ ] Implement, run `tests/test_saved_terms.py tests/test_label_changes.py tests/test_guarded_write.py`, commit.

### Task 3: API routes

**Files:** `finance_workflow/api/{schemas,services,app}.py`, `openapi.json`, `web/src/api/{types,client}.ts`. Create `tests/test_api/test_saved_terms.py`.

**Interfaces:** Produces
- `GET /api/v1/taxonomy/terms` (`listSavedTerms`) → `SavedTermList { items: SavedTermOut[], source_fingerprint }`
- `POST /api/v1/taxonomy/terms/delete` (`deleteSavedTerm`), body `DeleteTermRequest { confirmed: true, source_fingerprint, dimension, term_id }` → `DeleteTermResponse { cache_status }`
- Errors: `term_not_found` is 404. `stale_change`, `term_has_children`, `workbook_locked`, `unsupported_feature` and `change_rejected` are 409.
- `apiClient.savedTerms()` and `apiClient.deleteSavedTerm(body)`

- [ ] Failing tests: list then delete, the index refreshes, each error code, `confirmed: false` is 422, a foreign Origin is 403, and the frozen contract matches.
- [ ] Implement, regenerate the types, run `tests/test_api`, commit.

### Task 4: Saved terms on the Organize page

**Files:** Create `web/src/features/organize/saved_terms.ts` and `web/tests/saved_terms.test.ts`. Modify `organize_page.ts`, `organize_state.ts` (reload message), `components.css`, `docs/quickstart.md`, `web/e2e/organize.spec.ts`.

**Interfaces:** Produces `createSavedTerms({ client, say, setBusy, reload })` → `{ element, sync(sourceFingerprint) }`.

- A `<details>` at the top of the Organize controls, with a **Kind** select (Purpose, Flow, Merchant, Tag) and an **Only unused** checkbox. The label is "Kind" because the page already has a "Show".
- The list reloads when the page loads a different workbook version, and on `finance:refreshed`.
- Usage text: `Not used`, `1 row`, `212 rows`, or `Has sub-categories. Delete those first.` with Delete disabled.
- After a delete the groups reload, the message is `Deleted the Flow “tar”.`, and focus moves to the next Delete button.
- If the workbook changed, nothing is deleted, the list reloads and the page says so.

- [ ] Failing tests for the behaviour above, including loading, empty and error states, Cancel, and Review Focus 3 and 4.
- [ ] Implement. E2e: delete an unused term, then one in use, and see its row return to Needs labels.
- [ ] Update the quickstart: how to delete, and that rename and move stay Excel-only.
- [ ] Run every suite, check the page in a browser at 375 px and 1280 px, commit.

## Handing over

1. One fresh reviewer reads the whole branch.
2. Build `web/dist`.
3. Tell the owner to apply any open import review, then restart the API. The new routes need the restart, and it clears open reviews.
