# Import Review Safety Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stop approved import rows from losing or changing their values without the owner meaning it, and make "import in rounds" depend on approval instead of the selection.

**Architecture:** All changes are in the web Import page state (`import_state.ts`, `bulk_review.ts`) and its view (`import_page.ts`, `import_table.ts`). The backend is unchanged. Five rules:
- An approved row is locked.
- Batch actions never touch approved rows.
- The selection is cleared after every batch.
- Suggestion groups list only rows still undecided.
- "Import approved rows only" leaves out every row that is not approved.

**Tech Stack:** TypeScript + Vite, Vitest/jsdom, Playwright.

**Spec:** No separate document. The spec is the ponytail review of 2026-12-24 in the conversation. Its findings are numbered 1–10, and this plan implements 1, 2, 3, 4, 5, 7, 8 and 10. Finding 9 needs no code of its own: the revamp in 8 covers it. Finding 6 (the "no longer available" notice) is out of scope. Requirements:
- **S1:** Creating or removing a draft never clears an entry that is already in the workbook. Only a draft the owner removed is cleared (finding 1).
- **S2:** After any batch action the selection is empty (finding 2).
- **S3:** "Accept this suggestion for these rows" never changes a row that is approved, left out or skipped (finding 3).
- **S4:** An approved row's form is read-only. Unticking "I approve this classification" unlocks it, and batches skip approved rows (finding 5).
- **S5:** "Import only selected rows" is replaced by "Import approved rows only". It leaves out every row that is neither approved nor a skipped duplicate, includes every approved row, and ignores the selection (findings 7, 8 and 10).

## Global Constraints

- Tests and fixtures use synthetic data only.
- No backend or API change. `finance_workflow/` and `openapi.json` stay as they are.
- Copy is exact:
  - "Import approved rows only"
  - "Approve at least one row first."
  - "Approved rows are locked. Untick I approve this classification to change one."
  - "All selected rows are approved. Untick I approve this classification on a row to change it."
- Commands run from `web/` unless shown otherwise. The unit suite is `npx vitest run`. The e2e suite is `PLAYWRIGHT_CHANNEL=chrome npx playwright test`.

## Review Focus

1. **Batch on a selection that is all approved rows.** Nothing changes, and the owner is told why. Task 4 test `a batch on only approved rows changes nothing and says so`.
2. **"Import approved rows only" with no approved row.** It refuses with "Approve at least one row first." Task 2 test `importOnlyApproved with nothing approved throws`.
3. **An approved row that was left out earlier.** "Import approved rows only" brings it back in. Task 2 test `importOnlyApproved includes approved rows and leaves out the rest`.
4. **Suggestion groups after Continue.** Auto-skipped ledger rows are not in any group. Task 3 test `groups exclude approved, left-out and skipped rows`.
5. **Removing a draft that a locked, approved row uses.** It is still cleared, and the row's approval drops when its Purpose clears. Task 1 keeps the existing test `removing a chosen draft clears the choice and it is never sent` green.

---

### Task 1: Commit the draft-pruning fix

**Files (already changed in the working tree):**
- `web/src/state/taxonomy_drafts.ts`: the `removed` set and `wasRemoved(id: string): boolean`
- `web/src/features/import/import_state.ts`: `pruneDrafts` uses `state.drafts.wasRemoved`, and `DRAFT_ID` is deleted
- `web/tests/import_page.test.ts`: `creating a Flow on one row keeps %s on an approved row`

**Interfaces:**
- Produces: `DraftStore.wasRemoved(id: string): boolean`. It is true only for IDs dropped by `remove()`, including cascaded children.

- [ ] **Step 1: Prove the test guards the fix.** Run `git stash push src/features/import/import_state.ts src/state/taxonomy_drafts.ts`, then `npx vitest run tests/import_page.test.ts`. Expected: FAIL, `expected '' to be 'Expense'`. Then run `git stash pop`.
- [ ] **Step 2: Run the suite.** Run `npx vitest run && npm run typecheck`. Expected: all pass (220) and typecheck is clean.
- [ ] **Step 3: Commit.**

```bash
git add web/src/state/taxonomy_drafts.ts web/src/features/import/import_state.ts web/tests/import_page.test.ts
git commit -m "fix(import): only a removed draft clears row choices"
```

---

### Task 2: "Import approved rows only" replaces "Import only selected rows"

**Files:**
- Modify: `web/src/features/import/import_state.ts` (replace `importOnlySelected`)
- Modify: `web/src/features/import/import_page.ts` (button label and handler)
- Modify: `web/tests/import_state.test.ts`, `web/tests/import_rounds.test.ts`, `web/e2e/import-review.spec.ts`
- Modify: `docs/quickstart.md`, the "Import in rounds" paragraph

**Interfaces:**
- Produces: `importOnlyApproved(state: ImportReviewState): ImportReviewState`. It throws `Error("Approve at least one row first.")` when no row is approved. `importOnlySelected` is deleted.

- [ ] **Step 1: Write the failing tests** in `import_state.test.ts`, inside the `leaving rows out` describe, which defines `dup`. Delete both `importOnlySelected` tests and add these:

```ts
test("importOnlyApproved includes approved rows and leaves out the rest", () => {
  let state = createImportState(preview([row("a"), row("b"), row("c"), dup("s", ["date"])]));
  state = setLeftOut(setRow(state, "a", values, true), ["a"], true); // approved, but left out earlier
  state = setDuplicate(state, "s", "skip");
  state = importOnlyApproved(selectRows(state, ["b"], true));       // selection is ignored
  expect(["a", "b", "c", "s"].map((id) => state.rows.get(id)!.leftOut)).toEqual([false, true, true, false]);
  expect(state.rows.get("s")!.values.duplicate).toBe("skip");
});

test("importOnlyApproved with nothing approved throws", () => {
  expect(() => importOnlyApproved(createImportState(preview([row("a")])))).toThrow("Approve at least one row first.");
});
```

  In `import_rounds.test.ts`, rename the first test to `import approved rows only leaves the rest out`. Approve row `a` with `setRow`-equivalent UI steps (pick Purpose "Rent" in row a, then tick its approve box) instead of ticking Select. Click `Import approved rows only`. Expect `Left out for later` = `"2"` and the button `Apply 1 reviewed row`.

- [ ] **Step 2: Run the tests to see them fail.** Run `npx vitest run tests/import_state.test.ts tests/import_rounds.test.ts`. Expected: FAIL because `importOnlyApproved` is not exported and the button is missing.
- [ ] **Step 3: Implement.**
  - Rule for `importOnlyApproved`: a row with `approved` true gets `leftOut` false. A row with `values.duplicate === "skip"` is unchanged. Every other row gets `leftOut` true.
  - Page: change the label to `Import approved rows only` and the handler to `update(importOnlyApproved)`.
  - e2e `import in two rounds`: change the button name only. Round 1 approves market and skips groceries, so bus is still left out.
  - Quickstart: "Approve about 10 rows … then choose **Import approved rows only**; every row you have not approved is marked **Leave out for now**."
- [ ] **Step 4: Run the tests to see them pass.** Run `npx vitest run && npm run typecheck`. Expected: all pass.
- [ ] **Step 5: Commit.**

```bash
git add web docs/quickstart.md
git commit -m "feat(import): import approved rows only, independent of the selection"
```

---

### Task 3: Batches clear the selection; suggestion groups list only undecided rows

**Files:**
- Modify: `web/src/features/import/bulk_review.ts` (`groupBySuggestion`)
- Modify: `web/src/features/import/import_page.ts` (rebuild the group list on render; clear the selection after a batch)
- Test: `web/tests/bulk_review.test.ts`, `web/tests/import_rounds.test.ts`

**Interfaces:**
- Produces: `groupBySuggestion(state: ImportReviewState): SuggestionGroup[]`. This changes the signature, which today takes `rows: Row[]`. The function skips rows that are `approved`, `leftOut`, or have `values.duplicate === "skip"`.

- [ ] **Step 1: Write the failing tests.**
  - `bulk_review.test.ts` › `groups exclude approved, left-out and skipped rows`:
    - Set up rows `a`, `b`, `c` and `d`, all with the same `suggestion()`.
    - Approve `a`. Leave out `b`. Make `c` a duplicate set to Skip. Leave `d` undecided.
    - Expect `groupBySuggestion(state).flatMap((g) => g.ids)` to equal `["d"]`.
  - Update the existing `groupBySuggestion` test call sites to pass `state`.
  - `import_rounds.test.ts` › `a batch clears the selection`:
    - Select rows `a` and `b`, set Purpose "Rent" in the batch form, and click `Set these values on selected rows`. `confirmAction` is mocked to true.
    - Expect the text `0 selected`. Expect every `.import-table input[aria-label^="Select"]` to be unchecked.
  - `import_rounds.test.ts` › `accepting a suggestion leaves an approved row as it is`:
    - Set up rows `a` and `b`, both with `suggestion({ purpose_leaf_id: "rent", merchant_id: null })`. Give this test's taxonomy `flow_choices: [{ id: "flow_expense", display_name: "Expense" }]`. Approve `a` with Purpose `Rent` and Flow `Expense` chosen via row UI. Click `Accept this suggestion for these rows`.
    - Expect row `a`'s Flow input to keep its value.
    - Expect the group text to say `1 row with the same suggestion`.
- [ ] **Step 2: Run the tests to see them fail.** Run `npx vitest run tests/bulk_review.test.ts tests/import_rounds.test.ts`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - Build the `groups` `<ul>` contents inside `render()` from `groupBySuggestion(state)`, not once in `showReview`.
  - The Accept handler and the `setBatch` handler both end with `selectRows(next, next.selected, false)`.
- [ ] **Step 4: Run all web checks.** Run `npx vitest run && npm run typecheck`. Expected: all pass.
- [ ] **Step 5: Commit.**

```bash
git add web
git commit -m "fix(import): batches clear the selection and groups skip decided rows"
```

---

### Task 4: Approved rows are locked

**Files:**
- Modify: `web/src/features/import/import_state.ts` (`applyBatch`)
- Modify: `web/src/features/import/bulk_review.ts` (`batchSummary`)
- Modify: `web/src/features/import/import_table.ts` (`sync`)
- Modify: `web/src/features/import/import_page.ts` (the `setBatch` handler and the dialog copy)
- Test: `web/tests/bulk_review.test.ts`, `web/tests/import_rounds.test.ts`, `web/e2e/import-review.spec.ts`

**Interfaces:**
- Consumes: `groupBySuggestion(state)` from Task 3, which already excludes approved rows.
- Produces:
  - `applyBatch` skips rows whose `approved` is true.
  - `batchSummary(state, values)` returns `{ count, ids, values, lockedCount }`. `ids` and `count` cover only selected rows that are not approved, and `lockedCount` is the number of selected approved rows.

- [ ] **Step 1: Write the failing tests.**
  - `bulk_review.test.ts` › `a batch skips approved rows`:
    - Approve `a` with `rent`, then select `a` and `b`.
    - `applyBatch` with `{ ...values, purposeLeafId: "groceries" }` leaves `a` as `rent`, and `b` becomes `groceries`.
    - `batchSummary` returns `count` 1 and `lockedCount` 1.
  - `import_rounds.test.ts` › `an approved row's form is locked until unapproved`:
    - Approve row `a` through the UI. Expect its `fieldset.classification-form` `disabled` to be true and its approve box enabled.
    - Untick the approve box. Expect the fieldset to be enabled.
  - `import_rounds.test.ts` › `a batch on only approved rows changes nothing and says so`:
    - Approve `a`, select only `a`, and click `Set these values on selected rows`.
    - Expect `.load-state` to read `All selected rows are approved. Untick I approve this classification on a row to change it.`
    - Expect no dialog, and expect `a` to be unchanged.
- [ ] **Step 2: Run the tests to see them fail.** Run `npx vitest run tests/bulk_review.test.ts tests/import_rounds.test.ts`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - `sync`: `view.form.element.disabled = locked || skipped || out || choice.approved`. The approve box stays enabled when the row is approved and nothing else locks it.
  - `setBatch` handler:
    - When `plan.count === 0 && plan.lockedCount > 0`, say the "All selected rows are approved…" copy as `warn` and return.
    - When `lockedCount > 0`, add the line "Approved rows are locked. Untick I approve this classification to change one." to the dialog.
- [ ] **Step 4: Run all checks.** Run `npx vitest run && npm run typecheck && npm run build && PLAYWRIGHT_CHANNEL=chrome npx playwright test`. Expected: all pass. If an e2e test edits an approved row directly, untick its approve box first, and ledger that as a ruling.
- [ ] **Step 5: Commit.**

```bash
git add web
git commit -m "feat(import): approved rows are locked and batches skip them"
```

---

## Final checks

Run: `cd web && npx vitest run && npm run typecheck && npm run build && PLAYWRIGHT_CHANNEL=chrome npx playwright test`
Expected: everything passes. The backend is unchanged, so pytest is not needed. Run `.venv/bin/pytest -q` anyway if any file under `finance_workflow/` shows in `git diff --stat main`.
