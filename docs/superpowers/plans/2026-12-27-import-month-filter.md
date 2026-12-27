# Import Month Filter Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let the owner finish an import one month at a time, with rows already in the ledger out of the way.

**Architecture:** All changes are in the web Import page. `bulk_review.ts` decides which rows a view shows, `import_table.ts` hides the others, and `import_page.ts` owns the two dropdowns. A month is the string `YYYY-MM`, and `null` means all months. The backend, the API and workbook writes are unchanged.

**Tech Stack:** TypeScript + Vite, Vitest/jsdom, Playwright.

**Spec:** No separate document. The spec is the owner's request and answers of 2026-12-27 in the conversation:
- **S1:** Rows already in the ledger leave the main table. They are listed under a new Show option, "Already in the ledger (N)".
- **S2:** Only exact matches count as in the ledger: evidence `receipt` or `transaction id`. Possible duplicates matched on date stay in the main table.
- **S3:** A second dropdown, **Month**, sits beside Show. The two combine. Each month says how many rows are left, or "done".
- **S4:** Suggestion groups follow the chosen month. "All months" still covers the whole statement.
- **S5:** Selection and "Import approved rows only" stay exactly as they are. The owner dropped that change.

## Global Constraints

- Work on branch `feat/import-month-filter`, created from `main`. Do not merge or push without the owner's word.
- Tests and fixtures use synthetic data only. Never open `data/workbooks/finance.xlsx`.
- No change under `finance_workflow/`, and no new dependency.
- Leave the owner's running API on port 8765 alone. The e2e suite uses its own ports.
- Copy is exact (`·` is U+00B7):
  - Show options: `All rows to review` (was `All rows`, which would no longer be true) and, last, `Already in the ledger (2)`
  - Month options: `All months`, `January 2026 · done`, `March 2026 · 2 left`
  - Table caption: `Statement rows: showing 2 of 5`, plus ` · 3 already in the ledger` when that count is above 0
  - Preview message: `Preview ready: 4 rows to review.`, plus ` 2 already in the ledger.` when that count is above 0. The row count excludes ledger rows.
  - Group with a month chosen: `3 rows in March 2026 with the same suggestion: …`, and its dialog title `Approve the suggestion for 3 rows in March 2026?`. With all months, both stay as they are today.
- Commands run from `web/`. The unit suite is `npx vitest run` (227 pass today). The e2e suite is `PLAYWRIGHT_CHANNEL=chrome npx playwright test`.

## Review Focus

1. **A statement that is already fully imported.** The main table is empty, so the page must say why. Task 1, `a statement that is all in the ledger says so and lists the rows on request`.
2. **A ledger row the owner changes to Import.** It needs a decision again, so it must return to the main table and not block Apply from a hidden list. Task 1, `a ledger row set to Import returns to the main table`.
3. **A month whose rows were left out for later.** It must not say "done". Task 2, `months are listed in date order with what is left in each`.
4. **Continue after finishing the chosen month.** The page must not open on an empty month. Task 2, `Continue from %s opens on month "%s"`.
5. **January of two different years.** They are separate options. Task 2, `months are listed in date order with what is left in each`.

---

### Task 1: Ledger rows move to their own Show option

**Files:**
- Modify: `web/src/features/import/bulk_review.ts`, `import_state.ts`, `import_page.ts`, `import_table.ts` (all in that folder)
- Modify: `docs/quickstart.md`
- Test: `web/tests/bulk_review.test.ts`, `web/tests/import_rounds.test.ts`, `web/e2e/import-review.spec.ts`

**Interfaces:**
- Produces, in `bulk_review.ts`:
  - `RowFilter` gains `"ledger"`.
  - `isInLedger(row: Row): boolean`

- [ ] **Step 1: Create the branch.** Run `git switch -c feat/import-month-filter`.
- [ ] **Step 2: Write the failing tests.**

In `bulk_review.test.ts`, with the two constants at the top of the file:

```ts
const inLedger = { duplicate_candidate: true, duplicate_evidence: ["receipt"] };
const ids = (rows: { transaction_id: string }[]) => rows.map((r) => r.transaction_id);

test("rows already in the ledger show only under their own filter", () => {
  const state = createImportState(preview([
    row("new", { suggestion: suggestion() }),
    row("old", { ...inLedger, suggestion: suggestion() }),
    row("same-id", { ...inLedger, duplicate_evidence: ["transaction id"] }),
    row("maybe", { duplicate_candidate: true, duplicate_evidence: ["date", "expense"] }),
  ]));
  expect(ids(filterRows(state, "all"))).toEqual(["new", "maybe"]);
  expect(ids(filterRows(state, "suggested"))).toEqual(["new"]);
  expect(ids(filterRows(state, "abstained"))).toEqual(["maybe"]);
  expect(ids(filterRows(state, "duplicate"))).toEqual(["maybe"]);
  expect(ids(filterRows(state, "ledger"))).toEqual(["old", "same-id"]);
});

test("a ledger row set to Import returns to the main table", () => {
  const state = setDuplicate(createImportState(preview([row("old", inLedger)])), "old", "import");
  for (const filter of ["all", "unresolved", "ledger"] as const) expect(ids(filterRows(state, filter))).toEqual(["old"]);
});
```

In `import_rounds.test.ts`, with the three helpers beside `countFor`:

```ts
const inLedger = { duplicate_candidate: true, duplicate_evidence: ["receipt"] };
const shownRows = (root: HTMLElement) => root.querySelectorAll(".import-table tbody tr:not([hidden])").length;
function choose(root: HTMLElement, selector: string, value: string) {
  const select = root.querySelector<HTMLSelectElement>(selector)!;
  select.value = value;
  select.dispatchEvent(new Event("change"));
}

test("a statement that is all in the ledger says so and lists the rows on request", async () => {
  const client = { taxonomy: vi.fn(async () => taxonomy), createPreview: vi.fn(async () => preview([row("a", inLedger), row("b", inLedger)])) };
  const { page } = await open(client);
  expect(page.querySelector(".load-state")!.textContent).toBe("Preview ready: 0 rows to review. 2 already in the ledger.");
  expect(shownRows(page)).toBe(0);
  expect([...page.querySelector<HTMLSelectElement>("#row-filter")!.options].at(-1)!.text).toBe("Already in the ledger (2)");
  choose(page, "#row-filter", "ledger");
  expect(shownRows(page)).toBe(2);
  expect(page.querySelector(".import-table caption")!.textContent).toBe("Statement rows: showing 2 of 2 · 2 already in the ledger");
});
```

- [ ] **Step 3: Run them to see them fail.** Run `npx vitest run tests/bulk_review.test.ts tests/import_rounds.test.ts`. Expected: the 3 new tests FAIL.
- [ ] **Step 4: Implement.**
  - Move `IN_LEDGER` and its comment from `import_state.ts` to `bulk_review.ts`, and build `isInLedger` on it: a duplicate candidate with at least one of those evidence values. `startingDuplicate` calls `isInLedger`. The move goes this way because `import_state.ts` already imports from `bulk_review.ts`.
  - `filterRows`: `"ledger"` returns every `isInLedger` row, whatever its choice. Every other filter drops rows that are `isInLedger` and still set to Skip.
  - Page and table: the Show options, caption and preview message from Global Constraints. The count is `filterRows(state, "ledger").length`. The message after Continue is unchanged.
- [ ] **Step 5: Update the e2e test.** In `import in two rounds`, change round 2's `selectOption("all")` to `selectOption("ledger")`. After the market stall assertion, add `await page.locator("#row-filter").selectOption("all");`, because the groceries row is only a possible duplicate.
- [ ] **Step 6: Update `docs/quickstart.md`.** In "Import in rounds", replace "rows already in the ledger start as Skip" with "rows already in the ledger start as Skip and move to **Show: Already in the ledger**".
- [ ] **Step 7: Run the checks.** Run `npx vitest run tests/bulk_review.test.ts tests/import_rounds.test.ts tests/import_state.test.ts tests/ledger_table.test.ts && npm run typecheck`, then `PLAYWRIGHT_CHANNEL=chrome npx playwright test import-review`. Expected: all pass.
- [ ] **Step 8: Commit.**

```bash
git add src tests e2e ../docs/quickstart.md ../docs/superpowers/plans/2026-12-27-import-month-filter.md
git commit -m "feat(import): rows already in the ledger move to their own Show option"
```

---

### Task 2: Month dropdown beside Show

**Files:**
- Create: `web/src/format/month.ts`
- Modify: `web/src/features/ledger/ledger_table.ts` (its private `monthHeading` moves to the new file)
- Modify: `web/src/features/import/bulk_review.ts`, `import_table.ts`, `import_page.ts`
- Modify: `web/src/styles/components.css`, `docs/quickstart.md`
- Test: `web/tests/bulk_review.test.ts`, `web/tests/import_rounds.test.ts`, `web/e2e/import-review.spec.ts`

**Interfaces:**
- Consumes from Task 1: `isInLedger(row)`, and the test helpers `inLedger`, `ids`, `shownRows` and `choose`.
- Produces:
  - `monthHeading(dateIso: string): string` in `format/month.ts`, body unchanged. It accepts `2026-03-05` and `2026-03`.
  - `filterRows(state, filter, month: string | null = null): Row[]`
  - `monthCounts(state): { month: string; left: number }[]`, oldest month first
  - `table.sync(state, filter, month: string | null)`
  - In `createImportPage`, `let month: string | null` beside `filter`

- [ ] **Step 1: Write the failing tests.**

In `bulk_review.test.ts`:

```ts
test("months are listed in date order with what is left in each", () => {
  let state = createImportState(preview([
    row("jan27", { date_iso: "2027-01-02" }), row("mar", { date_iso: "2026-03-05" }),
    row("jan26", { date_iso: "2026-01-05" }), row("old", { ...inLedger, date_iso: "2026-02-01" }),
  ]));
  state = setRow(state, "jan26", values, true);
  const expected = [
    { month: "2026-01", left: 0 }, { month: "2026-02", left: 0 }, { month: "2026-03", left: 1 }, { month: "2027-01", left: 1 },
  ];
  expect(monthCounts(state)).toEqual(expected);
  // Left out for later is not done; a ledger row stays done either way.
  expect(monthCounts(setLeftOut(state, ["mar", "old"], true))).toEqual(expected);
});

test("Month combines with Show", () => {
  let state = createImportState(preview([row("a"), row("b"), row("c", { date_iso: "2026-03-05" })]));
  state = setRow(state, "a", values, true);
  expect(ids(filterRows(state, "all", "2026-01"))).toEqual(["a", "b"]);
  expect(ids(filterRows(state, "unresolved", "2026-01"))).toEqual(["b"]);
  expect(ids(filterRows(state, "unresolved", null))).toEqual(["b", "c"]);
});
```

In `import_rounds.test.ts`:

```ts
test("Month narrows the table, and its counts follow the decisions", async () => {
  const march = { date_iso: "2026-03-05" };
  const client = { taxonomy: vi.fn(async () => taxonomy), createPreview: vi.fn(async () => preview([row("b", march), row("c", march), row("a")])) };
  const { page } = await open(client);
  const months = () => [...page.querySelector<HTMLSelectElement>("#month-filter")!.options].map((o) => o.text);
  expect(months()).toEqual(["All months", "January 2026 · 1 left", "March 2026 · 2 left"]);
  choose(page, "#month-filter", "2026-03");
  expect(shownRows(page)).toBe(2);
  byText(page, "Select all shown rows")!.click();
  expect(page.querySelector(".selected-count")!.textContent).toBe("2 selected");
  await approveRent(page, "a");
  expect(months()[1]).toBe("January 2026 · done");
  expect(page.querySelector<HTMLSelectElement>("#month-filter")!.value).toBe("2026-03");
});

test.each([["2026-03", "2026-03"], ["2026-01", ""]])('Continue from %s opens on month "%s"', async (chosen, expected) => {
  const march = { date_iso: "2026-03-05" };
  const client = fakeClient(async () => ({
    workbook_applied: true, cache_status: "current", included_count: 1, skipped_count: 0, left_out_count: 1, refresh_required: false,
  }));
  const first = preview([row("a", { decision: approved }), row("b", { ...march, left_out: true })]);
  client.createPreview.mockResolvedValueOnce(first).mockResolvedValueOnce(preview([row("a", inLedger), row("b", march)]));
  client.saveDecisions.mockResolvedValue({ ...first, can_apply: true });
  const { page } = await open(client);
  choose(page, "#month-filter", chosen);
  await saveAndApply(page);
  byText(page, "Continue with the 1 left-out row")!.click();
  await flush();
  expect(page.querySelector<HTMLSelectElement>("#month-filter")!.value).toBe(expected);
});
```

- [ ] **Step 2: Run them to see them fail.** Run `npx vitest run tests/bulk_review.test.ts tests/import_rounds.test.ts`. Expected: the 5 new cases FAIL.
- [ ] **Step 3: Implement the rules in `bulk_review.ts`.**
  - A row's month is `date_iso.slice(0, 7)`. `filterRows` applies it on top of the Show filter, `"ledger"` included.
  - `monthCounts` lists every month in the statement, including months where all rows are in the ledger. A row counts as left when `choice.leftOut ? !isInLedger(row) : isUnresolved(state, row)`.
- [ ] **Step 4: Implement the dropdown in `import_page.ts`.**
  - It is a labelled `<select id="month-filter">`. The first option is `All months` with value `""`, and the other values are `YYYY-MM`.
  - Build the options once per preview. On render, change only their text, so an open menu stays stable.
  - Put it in its own `div.filter`. Wrap both `.filter` blocks in `div.filters`, styled `display: flex; flex-wrap: wrap; column-gap: 1rem;`, so each label stays with its select on a phone.
  - A new upload starts on all months. Continue keeps the chosen month while `monthCounts` of the new preview has `left > 0` for it, and otherwise starts on all months.
- [ ] **Step 5: Extend the e2e phone test.** At the end of `on a phone, the row filter hides the rows it filters out`, add:

```ts
await page.locator("#month-filter").selectOption("2026-01");
await expect(page.locator(".import-table tbody tr:visible")).toHaveCount(1);
expect(await page.locator(".filters").evaluate((n) => n.scrollWidth <= n.clientWidth)).toBe(true);
```

- [ ] **Step 6: Update `docs/quickstart.md`.** Add to the end of the "Import in rounds" paragraph: "To finish one month at a time, choose it in **Month** beside **Show**. Each month shows how many rows are left, or **done**."
- [ ] **Step 7: Run the checks.** Run `npx vitest run tests/bulk_review.test.ts tests/import_rounds.test.ts tests/ledger_table.test.ts tests/ledger_page.test.ts && npm run typecheck`, then `PLAYWRIGHT_CHANNEL=chrome npx playwright test import-review`. Expected: all pass.
- [ ] **Step 8: Commit.**

```bash
git add src tests e2e ../docs/quickstart.md
git commit -m "feat(import): filter statement rows by month"
```

---

### Task 3: Suggestion groups follow the month

**Files:**
- Modify: `web/src/features/import/bulk_review.ts`, `web/src/features/import/import_page.ts`, `docs/quickstart.md`
- Test: `web/tests/bulk_review.test.ts`, `web/tests/import_rounds.test.ts`

**Interfaces:**
- Consumes from Task 2: `monthHeading`, the page's `month`, and `choose(page, "#month-filter", …)`.
- Produces: `groupBySuggestion(state, month: string | null = null): SuggestionGroup[]`

- [ ] **Step 1: Write the failing tests.** In `import_rounds.test.ts`, change the mock to `confirmAction: vi.fn(async () => true)` and import `confirmAction` from the mocked module.

```ts
// bulk_review.test.ts
test("groups follow the chosen month", () => {
  const same = { suggestion: suggestion() };
  const state = createImportState(preview([row("a", same), row("b", { ...same, date_iso: "2026-03-05" })]));
  expect(groupBySuggestion(state, "2026-03").map((g) => g.ids)).toEqual([["b"]]);
  expect(groupBySuggestion(state).map((g) => g.ids)).toEqual([["a", "b"]]);
});

// import_rounds.test.ts
test("accepting a suggestion with a month chosen approves only that month", async () => {
  const suggested = { suggestion: suggestion({ purpose_leaf_id: "rent", merchant_id: null }) };
  const client = {
    taxonomy: vi.fn(async () => taxonomy),
    createPreview: vi.fn(async () => preview([row("a", suggested), row("b", { ...suggested, date_iso: "2026-03-05" })])),
  };
  const { page } = await open(client);
  choose(page, "#month-filter", "2026-03");
  expect(page.querySelector(".groups li")!.textContent).toContain("1 row in March 2026 with the same suggestion");
  byText(page, "Accept this suggestion for these rows")!.click();
  await flush();
  expect(confirmAction).toHaveBeenLastCalledWith(expect.objectContaining({ title: "Approve the suggestion for 1 row in March 2026?" }));
  const rowState = (id: string) => page.querySelector(`.import-table tr[data-transaction-id="${id}"] .row-state`)!.textContent;
  expect([rowState("a"), rowState("b")]).toEqual(["Needs a decision.", "Approved."]);
  choose(page, "#month-filter", "");
  expect(page.querySelector(".groups li")!.textContent).toContain("1 row with the same suggestion");
});
```

- [ ] **Step 2: Run them to see them fail.** Run `npx vitest run tests/bulk_review.test.ts tests/import_rounds.test.ts`. Expected: the 2 new tests FAIL.
- [ ] **Step 3: Implement.** `groupBySuggestion` skips rows outside `month`. `renderGroups` passes the page's `month` and uses the group copy from Global Constraints. Both group buttons already act on `group.ids`, so they need no other change.
- [ ] **Step 4: Update `docs/quickstart.md`.** After the Month sentences from Task 2, add: "The suggestion groups then cover only that month; **All months** covers the whole statement."
- [ ] **Step 5: Run the checks.** Run `npx vitest run` and `npm run typecheck` in parallel, then `PLAYWRIGHT_CHANNEL=chrome npx playwright test`. Expected: all pass, with 237 unit tests (227 plus 10 new).
- [ ] **Step 6: Commit.**

```bash
git add src tests ../docs/quickstart.md
git commit -m "feat(import): suggestion groups follow the chosen month"
```

---

## Handing over

1. Confirm that `git diff --stat main` lists nothing under `finance_workflow/`. If it does, run `.venv/bin/pytest -q` from the repo root.
2. Run `npm run build`. The owner's running API serves `web/dist`, so the new page loads on the next reload. No API restart is needed.
3. Tell the owner to apply any open review round **before** reloading, because a review lives only in the open page.
