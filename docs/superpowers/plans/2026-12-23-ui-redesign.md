# Web App Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the tab-bar shell with a dark, sidebar-navigated app that shows what needs a decision, guides a first run, and gives every page the same header, states, chips and readable tables.

**Architecture:**
- Presentation only. No API, domain or write-path changes.
- A new `web/src/shell/` module owns navigation, status, badges and responsive behaviour. `main.ts` shrinks to registering pages.
- Design tokens move into `web/src/styles/tokens.css`, and a unit test enforces their contrast pairs.
- Shared `page_header` and `status_chip` components replace the per-page ad-hoc headings and state text.

**Tech Stack:** Framework-free TypeScript, Vite, CSS custom properties, Vitest + jsdom, Playwright. No new dependencies; icons are inline SVG and fonts are the system stack.

**Spec:** `docs/superpowers/specs/2026-12-23-ui-redesign-design.md` (design job, tokens, layout, D1–D4). Branch from `main` (3c3f725 or later), and copy this plan and spec onto the branch before Task 1.

## Global Constraints

**Tokens, type and copy**
- Use the token hex values exactly: `--bg #0f1412`, `--surface #171e1b`, `--raised #1f2824`, `--line #2e3a35`, `--ink #e8eee9`, `--muted #9aa8a1`, `--action #7fd1a8`, `--suggest #8fb3ff`, `--warn #f0b660`, `--danger #ff8a80`, `--focus #ffd166`. No other hex values outside `tokens.css`.
- Text contrast is at least 4.5:1 for every pair the UI uses (Task 1 lists them).
- Font is the system UI stack, weights 400 and 600 only. The type scale is 0.875rem / 1rem / 1.25rem / 1.75rem. Amounts use `tabular-nums` and are right-aligned. All copy is sentence case, with no all-caps.

**Accessibility**
- State is never shown by color alone: every chip has text.
- Icons are `aria-hidden="true"` and live next to a text label.
- One `h1` per page.
- Focus is visible on every control (`:focus-visible` with `--focus`).
- Respect `prefers-reduced-motion`. Never use `transition: all`.

**Routes and layout**
- Hash routes stay as they are: `#start`, `#import`, `#organize`, `#ledger`, `#analytics`.
- An empty hash goes to `#start` when `transaction_count === 0`, and otherwise to `#ledger`.
- Below `48rem` the sidebar becomes a top bar with a **Menu** button, and pages never scroll horizontally.

**Behaviour, data and tests**
- Existing control names, action verbs and behaviour do not change. No `console.*`, and no browser storage of finance data.
- Tests and screenshots use synthetic fixtures only.
- Web commands run in `web/`. Run e2e as `PLAYWRIGHT_CHANNEL=chrome npm run test:e2e` with port 5173 free.

## Review Focus

1. **First run with an empty workbook.** The landing page is Get started. Step 1 is actionable, steps 2–4 explain what to do, and no page shows a blank list without an explanation. Owners: Tasks 3 and 4.
2. **The API is unreachable when the app loads.** The sidebar status says so in text with the warn tone, badges are hidden rather than showing "0", and the pages still render their own error states. Owner: Task 2.
3. **Phone width (375px) on Ledger and Organize.** There is no horizontal scroll, every value keeps its column label, and the Edit, Check and Apply buttons are reachable. Owners: Tasks 5 and 6.
4. **Keyboard only.** The skip link reaches main, the Menu button opens and closes with Enter/Escape and returns focus, and every Tab stop shows the yellow focus ring. Owners: Tasks 2 and 6.
5. **Long content.** A 200-character description and an amount of 10,000,000.00 wrap or fit without breaking the row or overlapping the amount column. Owner: Task 5.

---

### Task 1: Design tokens and base styles

**Files:**
- Create: `web/src/styles/tokens.css`, `web/src/styles/base.css`, `web/src/styles/components.css`
- Delete: `web/src/styles.css`. Move its existing component rules into `components.css`, rewritten to use the tokens.
- Modify: `web/src/main.ts` (import the three files in the order tokens, base, components). Also update any other `styles.css` import (grep for it).
- Test: `web/tests/design_tokens.test.ts`

**Interfaces:**
- Produces:
  - CSS custom properties named exactly as in the Global Constraints, plus:
    - spacing: `--space-1` 0.25rem, `--space-2` 0.5rem, `--space-3` 0.75rem, `--space-4` 1rem, `--space-6` 1.5rem
    - radius: `--radius-sm` 4px (nav items, badges, chips), `--radius` 6px (panels, inputs, buttons)
    - type scale: `--text-sm` 0.875rem, `--text-md` 1rem, `--text-lg` 1.25rem, `--text-xl` 1.75rem
  - `color-scheme: dark` on `:root`.
  - Button classes `button` (primary, on `--action`), `button secondary` (outline) and `button quiet` (text). These are the existing class names, so call sites keep working.
  - Form controls (`input`, `select`, `textarea`) use `--raised` and `--line`, with a `--focus` ring.

- [ ] **Step 1: Write the failing test.** It reads `src/styles/tokens.css` with `node:fs` and parses the `--name: #hex` lines.

```ts
const PAIRS: [string, string][] = [
  ["--ink", "--bg"], ["--ink", "--surface"], ["--ink", "--raised"],
  ["--muted", "--bg"], ["--muted", "--surface"], ["--muted", "--raised"],
  ["--bg", "--action"],            // text on primary buttons
  ["--action", "--bg"], ["--suggest", "--bg"], ["--warn", "--bg"], ["--danger", "--bg"],
  ["--action", "--surface"], ["--suggest", "--surface"], ["--warn", "--surface"], ["--danger", "--surface"],
];
it.each(PAIRS)("%s on %s meets 4.5:1", (fg, bg) => expect(contrast(tokens[fg], tokens[bg])).toBeGreaterThanOrEqual(4.5));
it("declares every token with the spec hex", () => expect(tokens["--bg"]).toBe("#0f1412") /* …all eleven */);
it("no hex colors outside tokens.css", () => { /* scan src/styles/*.css except tokens.css and src/**/*.ts for /#[0-9a-f]{3,8}\b/i */ });
```

`contrast` is the WCAG relative-luminance ratio, written as a helper in the test file.

- [ ] **Step 2: Run it and confirm it fails**

Run: `npx vitest run tests/design_tokens.test.ts`
Expected: FAIL with ENOENT for `tokens.css`.

- [ ] **Step 3: Create the three CSS files and delete `styles.css`.** If a listed pair fails, stop and report it. Do not change a spec hex without a ruling.

- [ ] **Step 4: Run the tests and build**

Run: `npx vitest run tests/design_tokens.test.ts && npm run -s typecheck && npm run -s build`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add web/src/styles web/src/main.ts web/tests/design_tokens.test.ts && git rm web/src/styles.css
git commit -m "feat(web): dark ledger design tokens with enforced contrast"
```

### Task 2: Sidebar app shell

**Files:**
- Create: `web/src/shell/app_shell.ts`, `web/src/shell/nav.ts`, `web/src/shell/icons.ts`, `web/src/styles/shell.css`
- Modify: `web/src/main.ts` (register the pages and call `createAppShell`), `web/src/api/client.ts` (nothing new if `labelGroups` already accepts `page_size`)
- Modify: `web/e2e/dev-proxy.spec.ts` (it expects heading "Finance review"; change it to expect the sidebar's app name "Finance" as a link and the active page's `h1`)
- Test: `web/tests/app_shell.test.ts`

**Interfaces:**
- Consumes: `appStore` (`status`, `statusError`), `apiClient.refresh`, `apiClient.status`, `apiClient.labelGroups`.
- Produces:
  - `interface PageDef { id: string; title: string; group: "start" | "work" | "insight"; icon: IconName; render(container: HTMLElement): void }`
  - `type IconName = "start" | "import" | "organize" | "ledger" | "analytics" | "refresh" | "menu"`
  - `icon(name: IconName): SVGSVGElement`, built with `createElementNS`: 18×18, viewBox `0 0 24 24`, `stroke="currentColor"`, stroke-width 1.5, `fill="none"`, `aria-hidden="true"`, `focusable="false"`.
  - `createAppShell(root: HTMLElement, pages: PageDef[], deps: { client: ApiClient; store: Store }): { show(): void; refreshBadges(): Promise<void>; refresh(): Promise<void> }`. `refresh()` is the sidebar button's action (POST refresh, reload status, dispatch `finance:refreshed`); pages that need it receive it at registration.
  - `defaultRoute(status: WorkbookStatus | null): "start" | "ledger"` (exported from `nav.ts`).
- Markup:
  - The skip link is first, with the text "Skip to content", pointing to `#main`.
  - The sidebar is `<aside class="sidebar" id="sidebar">`, 220px wide, with the item and active styling from the spec (Layout → Sidebar). It contains:
    - the app name as a link to `#start`, text "Finance"
    - a `role="status"` index line: dot plus text, using the existing `renderStatus` wording
    - the **Refresh from workbook** button (same behaviour as today, including the `finance:refreshed` event)
    - `<nav aria-label="Sections">` holding one "Get started" link, then the groups **Work** (Import, Organize, Ledger) and **Insight** (Analytics), each with a visible group heading
  - The main area is `<main id="main" tabindex="-1">`.
- Badges:
  - Organize badge text is the `total` of `labelGroups({ status: "needs_review", page: 1, page_size: 1 })`. Its `aria-label` is `"<n> groups need review"`.
  - Ledger badge text is `status.transaction_count`. Its `aria-label` is `"<n> transactions"`.
  - Badges are hidden when the status or the request fails, or when n is 0.
  - Badges are bordered chips per the spec. The Organize badge text uses `--warn`.
  - Badges refresh on load, on `finance:refreshed`, and when `appStore.status` changes.
- Narrow screens:
  - Below 48rem, a top bar shows the app name and `.menu-button` (text "Menu" plus the menu icon, `aria-expanded`, `aria-controls="sidebar"`).
  - Opening sets `body[data-nav-open]`: the sidebar slides in off-canvas over `.nav-overlay`, a dimmed `<div>` with no role, and body scroll is locked.
  - The panel closes on: an overlay click, choosing a link, Escape (focus returns to the button), or a `matchMedia("(min-width: 48rem)")` change.
  - The slide uses `transform`, and is instant under `prefers-reduced-motion`.
- Navigation keeps `aria-current="page"` on the active link, and sets `document.title` to `"<Page> · Finance"`.

- [ ] **Step 1: Write failing tests.** Use jsdom and a fake client in the style of `tests/ledger_page.test.ts`.

```ts
it("renders groups in order with the active page marked", …)          // headings Work, Insight; links Get started, Import, Organize, Ledger, Analytics
it("defaultRoute sends an empty workbook to start", () => { expect(defaultRoute({ ...status, transaction_count: 0 })).toBe("start"); expect(defaultRoute({ ...status, transaction_count: 3 })).toBe("ledger"); expect(defaultRoute(null)).toBe("start"); })
it("shows badges with accessible counts and hides them on failure", …)   // "12 groups need review"; rejected labelGroups → badge hidden
it("menu button opens the off-canvas nav; overlay, link and Escape close it", …) // aria-expanded true/false; body[data-nav-open]; Escape → document.activeElement === button
it("status line reports an unreachable API in words", …)               // store statusError → text contains message, data-tone="warn"
it("every icon is hidden from assistive tech", …)                      // all svg[aria-hidden="true"]
```

- [ ] **Step 2: Run them and confirm they fail**

Run: `npx vitest run tests/app_shell.test.ts`
Expected: FAIL (module missing).

- [ ] **Step 3: Implement the shell, nav and icons, and move `mount()` out of `main.ts`.** Simple path icons are fine; draw them yourself, without copying an icon set.

- [ ] **Step 4: Run unit, typecheck, build and e2e**

Run: `npm run -s typecheck && npm run -s test:unit && npm run -s build && PLAYWRIGHT_CHANNEL=chrome npx playwright test`
Expected: all pass. Only `dev-proxy.spec.ts` needed a heading change.

- [ ] **Step 5: Commit**

```bash
git add web
git commit -m "feat(web): sidebar shell with grouped navigation, badges and mobile menu"
```

### Task 3: Get started page

**Files:**
- Create: `web/src/features/start/start_state.ts`, `web/src/features/start/start_page.ts`
- Modify: `web/src/main.ts` (register `start` first, group `"start"`, icon `"start"`, title "Get started")
- Test: `web/tests/start_state.test.ts`, plus `web/e2e/start.spec.ts`

**Interfaces:**
- Consumes: `WorkbookStatus`, the Organize needs-review count (use the same call as the shell badge; export it from `shell/nav.ts` as `needsReviewCount(client): Promise<number | null>`).
- Produces:
  - `interface StartStep { id: "load" | "import" | "organize" | "analyze"; title: string; detail: string; done: boolean; available: boolean; href: string | null }`
  - `startSteps(status: WorkbookStatus | null, needsReview: number | null): StartStep[]`
  - Each step's rule, title and link:

    | Step | Done | Available | Title | Link |
    |---|---|---|---|---|
    | load | `status?.cache_status === "current"` | always | "Load your workbook" | `null` |
    | import | `transaction_count > 0` | load done | "Import a statement" | `#import` |
    | organize | `transaction_count > 0 && needsReview === 0` | import done | "Give rows meaning" | `#organize` |
    | analyze | never | import done | "Read your month" | `#analytics` |

  - The load step renders a **Refresh from workbook** button that calls the same refresh as the sidebar. Pass the shell's `refresh()` (Task 2) into `createStartPage({ client, refresh })`; don't duplicate the logic.
- Copy, verbatim:
  - Page lede: "Four steps from an empty workbook to a readable month."
  - Explainer: "Purpose, Flow, Merchant and Tags start empty. Create them by typing a name in any of those fields while you import or organize; choose Create to add it."
  - R pointer: "For monthly trends and unusual expenses, open the read-only R dashboard."
- Each step shows "Done" or "To do" as text, with an icon. Steps that aren't available show "Do step N first".

- [ ] **Step 1: Write the failing unit test** covering all four steps for: status `null`; `stale` with 0 rows; `current` with 0 rows; `current` with 40 rows and 5 needing review; `current` with 40 rows and 0 needing review. Write the e2e test for a fresh `supported` workbook: an empty hash opens Get started, the step texts are visible, and Refresh marks step 1 "Done".
- [ ] **Step 2: Run them and confirm they fail**

Run: `npx vitest run tests/start_state.test.ts`
Expected: FAIL.

- [ ] **Step 3: Implement the state and page**

- [ ] **Step 4: Run the tests and e2e**

Run: `npm run -s test:unit && PLAYWRIGHT_CHANNEL=chrome npx playwright test e2e/start.spec.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add web
git commit -m "feat(web): get started checklist for a first run"
```

### Task 4: Shared page header, state message and status chip

**Files:**
- Create: `web/src/components/page_header.ts`, `web/src/components/status_chip.ts`
- Modify: `web/src/features/ledger/ledger_page.ts`, `import/import_page.ts`, `organize/organize_page.ts`, `analytics/analytics_page.ts` (replace each page's own top heading and intro note with `createPageHeader`), `web/src/styles/components.css`
- Test: `web/tests/page_header.test.ts`, plus updates to page tests that query the old heading

**Interfaces:**
- Produces:
  - `createPageHeader(opts: { title: string; lede: string; actions?: HTMLElement[] }): HTMLElement`. It returns a `<header class="page-header">` with an `h1` and a `p.lede`, and the actions sit right-aligned on wide screens.
  - `type ChipKind = "approved" | "pending" | "suggested" | "duplicate" | "attention" | "done"`
  - `createStatusChip(kind: ChipKind, text: string): HTMLSpanElement`. It returns `span.chip[data-kind]` with the text. The chip for `approved`/`done` carries a check glyph and `attention` carries an "!" glyph; glyphs are `aria-hidden`.
- Page ledes, verbatim:

  | Page | Lede |
  |---|---|
  | Ledger | "Your transactions. Edit a row's date, description or amounts." |
  | Import | "Bring in one M-Pesa statement. Review every row before it is added." |
  | Organize | "Label rows that share a description, all at once." |
  | Analytics | "Totals for a month and where the money went." |

  The existing Ledger note keeps its links to Organize and the R dashboard, moved under the header.
- Empty states use the existing `load-state` `role="status"` elements. Update the copy where it is blank or generic, for example Ledger with 0 rows and no search: "No transactions yet. Import a statement to add rows." Any copy not listed here stays unchanged.

- [ ] **Step 1: Write failing tests:**
  - `createPageHeader` renders exactly one `h1` and the lede.
  - Each chip kind renders its text and `data-kind`.
  - The Ledger page with 0 rows shows the new empty copy.
  - Each page has exactly one `h1`, checked in jsdom.
- [ ] **Step 2: Run them and confirm they fail**

Run: `npx vitest run tests/page_header.test.ts tests/ledger_page.test.ts`
Expected: FAIL.

- [ ] **Step 3: Implement the components and replace the four page headings.** In `ledger_table.ts` and the import and organize tables, use `createStatusChip` for the Review/status cells: Approved → `approved`, Pending review → `pending`, suggestion text → `suggested`, possible duplicate → `duplicate`, needs review → `attention`. Keep each cell's existing text exactly, so the e2e text assertions still match.

- [ ] **Step 4: Run unit, typecheck and e2e**

Run: `npm run -s typecheck && npm run -s test:unit && PLAYWRIGHT_CHANNEL=chrome npx playwright test`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add web
git commit -m "feat(web): one page header, status chips and clearer empty states"
```

### Task 5: Readable, responsive tables

**Files:**
- Modify: `web/src/features/ledger/ledger_table.ts`, `web/src/features/import/import_table.ts`, the Organize group table builder (in `organize_page.ts`), `web/src/format/money.ts`, `web/src/styles/components.css`
- Test: `web/tests/money.test.ts`, `web/tests/ledger_table.test.ts`

**Interfaces:**
- Produces:
  - `formatSignedKes(incomeMinor: number | null, expenseMinor: number | null): string`
    - an income-only row gives `"+KES 1,000.00"`
    - an expense-only row gives `"−KES 125.50"` (U+2212 minus sign)
    - a row with both gives `"+… / −…"`
    - a row with neither gives `"—"`
  - Every table body cell gets `data-label="<column header text>"`.
  - Amount cells get class `amount`, styled with `tabular-nums` and right-aligned.
  - `thead th` are sticky inside a scroll container.
- Below 48rem:
  - `table.responsive` rows render as blocks, and each cell shows `attr(data-label)` before its value.
  - The Actions cell stays last, and the Edit button is at least 44px tall.
- Long descriptions use `overflow-wrap: anywhere`, and the amount column never shrinks below its content (`white-space: nowrap`).

- [ ] **Step 1: Write failing tests.** The `formatSignedKes` cases above, plus large values (`1000000000` → `"−KES 10,000,000.00"`). The ledger table cells carry `data-label` matching their header, and amount cells have class `amount`.
- [ ] **Step 2: Run them and confirm they fail**

Run: `npx vitest run tests/money.test.ts tests/ledger_table.test.ts`
Expected: FAIL.

- [ ] **Step 3: Implement.** The Ledger keeps separate Income and Expense columns: signs are added inside each column's text, and `formatSignedKes` is used only where a single amount column exists (Organize spend). Tag tables `responsive`.

- [ ] **Step 4: Run unit and e2e.** If an e2e text match such as "99.00" breaks because of the sign, fix it with a looser regex. Do not drop the sign.

Run: `npm run -s test:unit && PLAYWRIGHT_CHANNEL=chrome npx playwright test`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add web
git commit -m "feat(web): signed tabular amounts and tables that reflow on phones"
```

### Task 6: Browser verification, polish and docs

**Files:**
- Modify: any CSS or markup the checker flags. `docs/quickstart.md` section 8: describe the sidebar, Get started and badges in two or three sentences. `README.md`: one line.
- Do not commit screenshots or checker output; add `web/.ui-check/` to `.gitignore`.

- [ ] **Step 1: Start the synthetic stack.** Start `web/e2e/serve_synthetic_api.py` on port 18765 with the `organize` fixture, then run `FINANCE_API_PORT=18765 npm run dev`. That command points the Vite proxy at the synthetic API.
- [ ] **Step 2: Run the checker on every page at both widths**

Run:
```bash
for p in start import organize ledger analytics; do node /Users/benlominyo/.openclaw/.claude/skills/senior-frontend/scripts/check_ui.mjs "http://127.0.0.1:5173/#$p" --out .ui-check/$p; done
```
Expected, for each page: no console errors, no horizontal overflow at 375px, no unlabeled controls, and every Tab stop has a visible focus.

- [ ] **Step 3: Read every screenshot.** Look at both widths per page. Fix anything that is misaligned, clipped, overlapping, low-contrast or missing state text. Re-run the checker until it is clean.
- [ ] **Step 4: Exercise the unhappy paths by hand, using Playwright or the browser:**
  - Stop the API and reload: the sidebar shows the unreachable message, badges are hidden, and pages show their error states.
  - Search with no matches.
  - Enter an invalid amount in Ledger Edit.
  - Use Menu with the keyboard at 375px.
  - Load a 200-character description row (add one to a scratch copy of the fixture, not the committed fixture, or reuse an existing long-text fixture if there is one).
- [ ] **Step 5: Stop both servers and run the full gate**

Run: `npm run -s typecheck && npm run -s test:unit && npm run -s build && PLAYWRIGHT_CHANNEL=chrome npx playwright test && cd .. && .venv/bin/python -m pytest -q tests/test_api/test_static_app_and_startup.py`
Expected: all pass, and nothing is listening on 5173 or 18765.

- [ ] **Step 6: Commit**

```bash
git add web docs/quickstart.md README.md .gitignore
git commit -m "docs: sidebar, get started and badges; polish from browser checks"
```

## Stop conditions

- **A spec token pair fails 4.5:1.** Stop and report the pair and its ratio. Do not adjust colors silently.
- **The checker is missing.** If `check_ui.mjs` cannot run (Playwright missing from both the project and a global install), say so and list exactly what was not verified.
- **An e2e test needs a behaviour change to pass.** Stop. A test may change only in its selectors or text matching, never in what it checks.
