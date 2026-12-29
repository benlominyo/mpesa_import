# Blocking Rows Panel Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** After the user stages decisions and Apply is still off, show a panel listing exactly which rows (and preview-level errors) block Apply, each with a reason.

**Architecture:** The server already decides `can_apply` in `_is_can_apply`. Split that rule into `_blockers(preview)` returning structured reasons; `can_apply` becomes `not blockers`, so the list cannot drift from the decision. The preview response gains a `blockers` array. The Import page renders it in place of the generic apply note, only when `state.phase === "staged" && !state.canApply`.

**Tech Stack:** Python (FastAPI, pydantic, pytest), TypeScript (Vite, vitest), frozen `openapi.json` contract.

**Spec:** Problem statement from the user conversation (2026-12-29): "a menu that shows the rows that are blocking Apply … it appears after I click Save decisions." Rule source: `finance_workflow/api/services.py:431` (`_is_can_apply`).

## Global Constraints

- `finance_workflow/api/openapi.json` is frozen; regenerate it only through the existing contract flow, then run `cd web && npm run generate:api-types` so `web/src/api/types.ts` matches (`check:api-types` must pass).
- The API response must stay free of private text beyond what `ImportRow` already exposes; blocker messages are fixed strings, max 300 chars.
- No behavior change to when Apply is allowed: `can_apply` must equal `not blockers` and all existing import tests must still pass.
- Reuse existing UI helpers (`el`, `button`) and the issues-list styling in `web/src/features/import/import_page.ts`.

## Review Focus

- Preview-level `error` issue with every row fine: panel lists it with no row link, not an empty panel.
- Row both unapproved and a duplicate with no decision: listed once per reason, not dropped.
- All rows left out or skipped: single "nothing left to import" blocker, not one per row.
- Row left out after being listed: disappears from the panel after the next Save decisions.
- 1000+ blocking rows: panel stays usable (capped display with a "N more" line).

---

### Task 1: Server returns structured blockers

**Files:**
- Modify: `finance_workflow/api/services.py` (`_is_can_apply`, `preview_response`)
- Modify: `finance_workflow/api/schemas.py` (new `PreviewBlocker`, field on `ImportPreview`)
- Modify: `finance_workflow/api/openapi.json`
- Test: `tests/test_api/test_import_review.py`

**Interfaces:**
- Produces: `PreviewBlocker(transaction_id: Optional[str], code: Literal["no_rows","duplicate_undecided","not_approved","nothing_to_import","error_issue"], message: constr(max_length=300))`; `ImportPreview.blockers: List[PreviewBlocker]`; `ImportService._blockers(self, preview: ChangePreview) -> list[PreviewBlocker]`.

- [ ] **Step 1: Write failing tests** in `tests/test_api/test_import_review.py`, using the existing preview fixtures there: `test_blockers_empty_when_can_apply` (assert `can_apply` true and `blockers == []`), `test_unapproved_row_listed` (assert one blocker with `code == "not_approved"` and that row's `transaction_id`), `test_undecided_duplicate_listed` (`code == "duplicate_undecided"`), `test_error_issue_listed_without_row` (`transaction_id is None`, `code == "error_issue"`), `test_all_left_out_gives_single_nothing_to_import`, and a parametrized check that `can_apply == (not blockers)` for each case above.
- [ ] **Step 2: Run** `pytest tests/test_api/test_import_review.py -k blockers -v`. Expected: FAIL (field missing).
- [ ] **Step 3: Implement** `_blockers` in `services.py` by moving the branch logic of `_is_can_apply` (lines 431-448) into it, appending one `PreviewBlocker` per failing row or issue with fixed messages; set `_is_can_apply = not self._blockers(preview)`; add `blockers=self._blockers(preview)` in `preview_response`; add the schema classes in `schemas.py`.
- [ ] **Step 4: Regenerate** `openapi.json` the way `tests/test_api/test_contract.py` expects, then run `pytest tests/test_api -v`. Expected: PASS, including the contract test.
- [ ] **Step 5: Commit** `git add finance_workflow tests && git commit -m "feat(api): list blockers on import preview"`

### Task 2: Typed client contract

**Files:**
- Modify: `web/src/api/types.ts` (generated)
- Test: `web/tests/import_fixtures.ts`

**Interfaces:**
- Consumes: `ImportPreview.blockers` from Task 1.
- Produces: `components["schemas"]["PreviewBlocker"]`; fixtures default `blockers: []`.

- [ ] **Step 1:** Run `cd web && npm run generate:api-types`; add `blockers: []` to the preview fixture in `web/tests/import_fixtures.ts`.
- [ ] **Step 2:** Run `npm run check:api-types && npx tsc --noEmit`. Expected: both pass.
- [ ] **Step 3: Commit** `git commit -am "chore(web): regenerate api types for blockers"`

### Task 3: Blocking rows panel on the Import page

**Files:**
- Modify: `web/src/features/import/import_page.ts` (render block around line 236-245)
- Create: `web/src/features/import/blocking_panel.ts`
- Test: `web/tests/blocking_panel.test.ts`, `web/tests/import_page.test.ts`

**Interfaces:**
- Consumes: `preview.blockers` (Task 2), `state.phase`, `state.canApply`.
- Produces: `renderBlockingPanel(blockers: Blocker[], describe: (transactionId: string) => string, onJump: (transactionId: string) => void): HTMLElement`, capped at 50 items with an "N more" line.

- [ ] **Step 1: Write failing tests:** `blocking_panel.test.ts` asserts one `li` per blocker with its message, a row button calling `onJump` with the transaction ID, no button for `transaction_id: null`, and the "N more" line above 50. `import_page.test.ts` asserts the panel appears when staged with `canApply false` and blockers present, is absent while `editing`, and is absent when `canApply` is true.
- [ ] **Step 2: Run** `cd web && npx vitest run tests/blocking_panel.test.ts tests/import_page.test.ts`. Expected: FAIL.
- [ ] **Step 3: Implement** `renderBlockingPanel` in the new file; in `import_page.ts` mount it beside `applyNote` and keep the generic note only when `blockers` is empty. `onJump` filters the table to that month and selects the row using the existing month/filter helpers.
- [ ] **Step 4: Run** `npx vitest run && npm run build`. Expected: all pass.
- [ ] **Step 5: Manual check:** start the API and `npm run dev`, import a statement with one unapproved row, click Save decisions, confirm the panel names the row. Report this honestly if skipped.
- [ ] **Step 6: Commit** `git commit -am "feat(web): show rows blocking Apply"`
