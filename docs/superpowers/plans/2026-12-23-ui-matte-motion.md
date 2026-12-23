# Matte Black, Bundled Type, Quiet Motion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:**
- Restyle the web app to a matte black, white-contrast finish.
- Bundle Source Serif 4 and Inter, with bolder and larger headings.
- Add the devlooper-style underline and scroll-shift motion.
- Put Get started in import-first order.

**Architecture:**
- Design only. No API, domain or state-shape changes; pages read the state they already have.
- Tokens change in `tokens.css`.
- Fonts ship as static files under `web/public/fonts/`, which Vite copies into `dist`.
- Motion is CSS transitions driven by one scroll watcher in the shell, which sets `body[data-scrolled]`.

**Tech Stack:**
- Framework-free TypeScript, Vite, CSS custom properties.
- Tests: Vitest + jsdom, Playwright.
- No new npm dependencies.

**Spec:** `docs/superpowers/specs/2026-12-23-ui-matte-motion-design.md`. It refines `2026-12-23-ui-redesign-design.md`. Branch from `main` (3dc9d37 or later). Copy this plan and its spec onto the branch before Task 1.

## Global Constraints

**Color**
- Use these hex values exactly:

  | Token | Hex |
  |---|---|
  | `--bg` | `#0b0b0c` |
  | `--surface` | `#141416` |
  | `--raised` | `#1c1c1f` |
  | `--line` | `#2c2c30` |
  | `--ink` | `#f4f4f2` |
  | `--muted` | `#a3a3a8` |
  | `--suggest` | `#9db4ff` |
  | `--warn` | `#e8b75c` |
  | `--danger` | `#ff8a80` |
  | `--focus` | `#ffd166` |

- `--action` is removed: no green anywhere. Primary buttons use `--ink` with `--bg` text.
- No hex values outside `tokens.css`. Text contrast must be at least 4.5:1.

**Type**
- Headings use `"Source Serif 4", Georgia, serif`; body uses `Inter, system-ui, sans-serif`. Both use `font-display: swap`.
- Font files:
  - `web/public/fonts/inter-latin-wght.woff2` and `web/public/fonts/source-serif-4-latin-wght.woff2`
  - license texts beside them: `inter-OFL.txt` and `source-serif-4-OFL.txt`
- Type scale:

  | Element | Weight | Size | Other |
  |---|---|---|---|
  | `h1` | 700 | 2.5rem | line-height 1.1, letter-spacing −0.01em |
  | `h2` | 650 | 1.5rem | |
  | `h3` | Inter 600 | 1.0625rem | |
  | Brand | 700 | 1.375rem | Source Serif 4 |
  | Labels, buttons, nav | 500–600 | 0.9375rem | |

**Motion**
- Tokens:

  | Token | Value |
  |---|---|
  | `--ease-fluid` | `cubic-bezier(.32,.72,0,1)` |
  | `--dur-base` | `.3s` |
  | `--dur-move` | `.45s` |
  | `--dur-slide` | `.7s` |
  | `--delay-slide` | `.12s` |

- Animate only `transform`, `opacity` and `filter`. Never use `transition: all`.
- Under `prefers-reduced-motion: reduce`, all transform transitions and the page-enter animation are off.
- Scroll state sets `body[data-scrolled]` above 48px and clears it below 24px.

**Scope**
- No API or backend changes, and no new app state: the owner directed "just add the design elements".
- Existing control names and action verbs stay. No `console.*`, no browser storage.
- Commands: run web commands in `web/`. Run e2e with `PLAYWRIGHT_CHANNEL=chrome npm run test:e2e`, with port 5173 free.
- Use synthetic fixtures only.

## Review Focus

1. **Reduced motion on.** Nothing slides or fades on scroll or navigation; the underline appears instantly. Owner: Task 3.
2. **Scrolling near the 48px threshold.** No flicker: the 24–48px hysteresis holds, and a fast scroll back to the top clears the state. Owner: Task 3.
3. **Fonts that fail to load** (blocked or missing file). Text still shows immediately in the fallback face, never invisible. Owner: Task 2 (`font-display: swap`, a file-presence test).
4. **Approved rows without green.** Approved and Done must stay distinguishable from Pending at a glance, with a filled white chip plus ✓ as text and shape. Owner: Task 1.
5. **An empty workbook after the reorder.** Step 1, Import, is available immediately, with no Refresh needed first. Refresh is still reachable under the list. Owner: Task 4.

---

### Task 1: Matte black tokens and restyled actions

**Files:**
- Modify: `web/src/styles/tokens.css`, `web/src/styles/components.css`, `web/src/styles/shell.css`, `web/src/styles/base.css`. Replace every `var(--action)`:
  - primary buttons: background `--ink`, text `--bg`
  - links, the nav active bar and the nav active icon: `--ink`
  - "ok" or "done" tones: `--ink`, with weight 600
  - `.status-chip[data-kind="approved"|"done"]`: filled, background `--ink`, text `--bg`
- Test: `web/tests/design_tokens.test.ts`

**Interfaces:**
- Produces:
  - The Global Constraints tokens. `--action` must not be defined anywhere.
  - A filled-chip rule for approved and done.

- [ ] **Step 1: Update the test.**
  - Set `SPEC` to the ten new hex values.
  - Set `PAIRS` to: `--ink` on `--bg`/`--surface`/`--raised`; `--muted` on all three; `--bg` on `--ink` (primary button and filled chip text); `--suggest`, `--warn` and `--danger` on `--bg`, `--surface` and `--raised`.
  - Add: `it("defines no --action token and no rule uses it", …)`. It scans every CSS file under `src/styles` for `--action`.
- [ ] **Step 2: Run it and confirm it fails**

  Run: `npx vitest run tests/design_tokens.test.ts`

  Expected: FAIL. The hex values differ, and `--action` is present.

- [ ] **Step 3: Change the tokens and replace every `var(--action)`** as listed under Files.
- [ ] **Step 4: Run the tests and build**

  Run: `npx vitest run tests/design_tokens.test.ts && npm run -s test:unit && npm run -s build`

  Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add web/src/styles web/tests/design_tokens.test.ts
git commit -m "feat(web): matte black finish with white-on-black actions"
```

### Task 2: Bundled Source Serif 4 and Inter, bolder headings

**Files:**
- Create:
  - `web/public/fonts/inter-latin-wght.woff2`, downloaded from `https://cdn.jsdelivr.net/fontsource/fonts/inter:vf@latest/latin-wght-normal.woff2`
  - `web/public/fonts/source-serif-4-latin-wght.woff2`, downloaded from `https://cdn.jsdelivr.net/fontsource/fonts/source-serif-4:vf@latest/latin-wght-normal.woff2`
  - `web/public/fonts/inter-OFL.txt`, downloaded from `https://raw.githubusercontent.com/google/fonts/main/ofl/inter/OFL.txt`
  - `web/public/fonts/source-serif-4-OFL.txt`, downloaded from `https://raw.githubusercontent.com/google/fonts/main/ofl/sourceserif4/OFL.txt`
  - `web/src/styles/fonts.css`
- Modify:
  - `web/src/main.ts` and `web/e2e/harness/review-controls.ts`: import `fonts.css` before `tokens.css`.
  - `web/src/styles/tokens.css`: add `--font-serif` and `--font-sans`.
  - `web/src/styles/base.css`: apply the type scale.
  - `web/src/styles/shell.css`: style the brand.
- Test: `web/tests/fonts.test.ts`

**Interfaces:**
- Produces:
  - `@font-face` rules:
    - `"Source Serif 4"`, weight range `200 900`, `url("/fonts/source-serif-4-latin-wght.woff2") format("woff2")`, `font-display: swap`
    - `"Inter"`, weight range `100 900`, `url("/fonts/inter-latin-wght.woff2") format("woff2")`, `font-display: swap`
  - Tokens: `--font-serif: "Source Serif 4", Georgia, serif` and `--font-sans: Inter, system-ui, -apple-system, "Segoe UI", sans-serif`.
  - Base rules: `:root` uses `--font-sans`; `h1`, `h2` and `.brand` use `--font-serif`, at the type scale in Global Constraints.

- [ ] **Step 1: Write the failing test.** It reads `src/styles/fonts.css`.

```ts
it("every @font-face url points to a committed woff2 with its license beside it", …)
  // for each url("/fonts/X.woff2") → exists public/fonts/X.woff2, size > 10_000 bytes, first 4 bytes "wOF2";
  // and public/fonts/<family-slug>-OFL.txt exists and contains "SIL OPEN FONT LICENSE"
it("every @font-face uses font-display: swap", …)
it("headings use the serif token and the scale", …)
  // base.css contains h1 rule with "var(--font-serif)", "font-weight: 700", "font-size: 2.5rem"
```

- [ ] **Step 2: Run it and confirm it fails**

  Run: `npx vitest run tests/fonts.test.ts`

  Expected: FAIL with ENOENT.

- [ ] **Step 3: Download the four files** (`curl -fsSL -o …`). Then confirm:
  - each `.woff2` starts with `wOF2`
  - each `.txt` contains `SIL OPEN FONT LICENSE`

  Then write `fonts.css` and the base type rules.

- [ ] **Step 4: Run the tests, then the build**

  Run: `npx vitest run tests/fonts.test.ts && npm run -s test:unit && npm run -s build && ls dist/fonts`

  Expected: PASS, and `dist/fonts` lists all four files.

- [ ] **Step 5: Commit**

```bash
git add web/public/fonts web/src/styles web/src/main.ts web/e2e/harness/review-controls.ts web/tests/fonts.test.ts
git commit -m "feat(web): bundle Source Serif 4 and Inter; bolder, larger headings"
```

### Task 3: Underline and scroll-shift motion

**Files:**
- Create:
  - `web/src/shell/scroll_state.ts`
  - `web/src/styles/motion.css`, imported last in `main.ts`
- Modify:
  - `web/src/shell/app_shell.ts`: start the watcher; add the page bar; restart the page-enter animation on navigation.
  - `web/src/styles/tokens.css`: add the motion tokens.
- Test: `web/tests/scroll_state.test.ts`, `web/tests/app_shell.test.ts`

**Interfaces:**
- Produces:
  - `watchScroll(win: Window, onChange: (scrolled: boolean) => void, enterAt = 48, leaveAt = 24): () => void`
    - Uses a passive scroll listener with `requestAnimationFrame` coalescing.
    - Calls `onChange` only when the state flips: true when `win.scrollY > enterAt`, false when `win.scrollY < leaveAt`, and unchanged between the two.
    - Calls once at start with the initial state. Returns an unsubscribe function.
  - The shell sets or clears `document.body.dataset.scrolled = "true"` from `watchScroll`.
  - `.page-bar`: a `div` with `aria-hidden="true"`. Because `page.render()` replaces everything inside `main`, the shell wraps the page bar and `main` in a new `div.content` that fills the grid's second column (`.page-bar` first, then `main`); the skip link still targets `#main`. It holds the current page title as text, updated in `show()`. It is hidden from assistive tech because the `h1` already names the page.
  - On every `show()`, the shell sets `main.dataset.enter = String(Date.now())`. In CSS, `main[data-enter] > *` runs `page-enter` with `--dur-base` and `--ease-fluid`. Restarting the animation is done by toggling the attribute: remove it, force a reflow with `void main.offsetWidth`, then set it.
- CSS in `motion.css`:
  - **Underline:**
    - `.nav-label` and `.lede a, .start-step a, .page-note a` get `position: relative` and `text-decoration: none`.
    - Their `::after` is 1px tall, `--ink`, at `bottom: -2px`, `left: 0`, `right: 0`, `transform: scaleX(0)`, `transform-origin: right`, `transition: transform var(--dur-move) var(--ease-fluid)`.
    - On `:hover` and `:focus-visible`, the `::after` gets `transform: none` and `transform-origin: left`.
    - Exclude `.nav-link[aria-current="page"] .nav-label::after`.
  - **Scroll shift:**
    - `.nav-list` and `.brand` get `transition: transform var(--dur-slide) var(--ease-fluid) var(--delay-slide), opacity var(--dur-slide) var(--ease-fluid) var(--delay-slide)`.
    - `body[data-scrolled] .nav-list` gets `transform: translateX(-6px)`; `body[data-scrolled] .brand` gets `opacity: .6`.
    - `.page-bar` is sticky at the top: opacity 0 with `transform: translateY(-8px)`, becoming opacity 1 and `transform: none` under `body[data-scrolled]`.
    - The page bar's backdrop is `--bg` at 85% via `color-mix`, with `backdrop-filter: blur(8px)`. Hide it below 48rem; there, the top bar padding compacts instead.
  - **Page enter:** `@keyframes page-enter { from { opacity: 0; transform: translateY(6px) } }`.
  - **Reduced motion:** `@media (prefers-reduced-motion: reduce)` sets transition none and transform none for the underline, nav list and page bar, and animation none for `main > *`. The underline then shows with no growth: `::after { transform: none }` on hover.

- [ ] **Step 1: Write failing tests**

```ts
// scroll_state.test.ts — fake window: { scrollY, addEventListener, removeEventListener }, requestAnimationFrame stubbed to run immediately
it("reports the initial state once", …)                                   // scrollY 0 → [false]
it("enters above 48 and leaves below 24 with hysteresis", …)              // 30 → no call; 60 → true; 40 → no call; 10 → false
it("unsubscribe removes the listener", …)
// app_shell.test.ts
it("navigation updates the page bar title and restarts page-enter", …)   // hash → #import: .page-bar text "Import", main.dataset.enter changed
it("scrolling sets and clears body[data-scrolled]", …)                    // set window.scrollY via Object.defineProperty, dispatch scroll
```

- [ ] **Step 2: Run them and confirm they fail**

  Run: `npx vitest run tests/scroll_state.test.ts tests/app_shell.test.ts`

  Expected: FAIL.

- [ ] **Step 3: Implement `watchScroll`, the shell wiring and `motion.css`**

- [ ] **Step 4: Run the unit tests, build and e2e**

  Run: `npm run -s typecheck && npm run -s test:unit && npm run -s build && PLAYWRIGHT_CHANNEL=chrome npx playwright test`

  Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add web/src web/tests
git commit -m "feat(web): underline and scroll-shift motion with reduced-motion fallbacks"
```

### Task 4: Get started in import-first order

**Files:**
- Modify: `web/src/features/start/start_state.ts`, `web/src/features/start/start_page.ts`, `web/src/styles/components.css`
- Test: `web/tests/start_state.test.ts`, `web/tests/start_page.test.ts`, `web/e2e/start.spec.ts`

**Interfaces:**
- Produces:
  - `StartStep.id` is now `"import" | "organize" | "analyze"`. Steps and copy are exactly as spec "Get started, import first".
  - Availability:

    | Step | Available when | Done when |
    |---|---|---|
    | import | `status !== null` | `transaction_count > 0` |
    | organize | import done | rows > 0 and needs-review 0 |
    | analyze | import done | never |

  - Locked text is "Do step 1 first", because both later steps depend on step 1.
  - Page:
    - Lede: "Three steps from an empty workbook to a readable month."
    - A page-level `p[role=status].form-status` sits above the list. It shows `appStore.get().statusError` with the warn tone.
    - Below the list, a `.start-refresh` block holds the note "Edited the workbook in Excel? Refresh so the app reads your changes." and a secondary button, "Refresh from workbook". Focus returns to that button after Refresh, as it does today.

- [ ] **Step 1: Update the tests to the new order.**
  - Titles and links: `[["Import a statement","#import"],["Give rows categories","#organize"],["Read your month","#analytics"]]`.
  - States for status `null`, for `current` with 0 rows, for 40 rows with 5 needing review, and for 40 rows with 0 needing review.
  - The page test: the error line sits above the list, and Refresh sits below the list and keeps focus.
  - The e2e test: with an empty-workbook-like state it isn't possible, so use the `supported` fixture. Steps 1 and 2 show Done/To do correctly, and Refresh is outside the `ol`.
- [ ] **Step 2: Run them and confirm they fail**

  Run: `npx vitest run tests/start_state.test.ts tests/start_page.test.ts`

  Expected: FAIL.

- [ ] **Step 3: Implement the reorder and copy.** Keep `needsReviewCount` from the shell. No new API calls.

- [ ] **Step 4: Run the unit tests and the start e2e**

  Run: `npm run -s test:unit && PLAYWRIGHT_CHANNEL=chrome npx playwright test e2e/start.spec.ts`

  Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add web
git commit -m "feat(web): get started is import-first; refresh is a sync action, not a step"
```

### Task 5: Browser verification and docs

**Files:**
- Modify: `docs/quickstart.md` (the Get started steps), `README.md` (one line noting the bundled fonts and their OFL licenses in `web/public/fonts/`)

- [ ] **Step 1: Start the synthetic stack.**
  1. Run `web/e2e/serve_synthetic_api.py` on port 18765 with the `organize` fixture, in a scratch directory.
  2. Run `FINANCE_API_PORT=18765 npx vite --strictPort`.
  3. Refresh the index.

- [ ] **Step 2: Run the senior-frontend checker on every page at both widths.** On this Mac, use a scratch copy launched with `channel: "chrome"`.

  Expected:
  - 0 console errors
  - 0 overflow
  - 0 Tab stops without a visible focus

  The only allowed issues are the 4 known combobox notices on Organize.

- [ ] **Step 3: Probe the motion with Playwright, and record the values.**
  - **Hover:** on a sidebar link, the label's `::after` computed transform changes from `matrix(0, …)` to `none` or identity.
  - **Scroll:** scroll the window to 100, then `body[data-scrolled]` is `"true"` and the `.nav-list` transform is `matrix(1,0,0,1,-6,0)` after 0.9s. Scroll to 0, then it clears.
  - **Reduced motion:** with `page.emulateMedia({ reducedMotion: "reduce" })`, the `.nav-list` `transition-duration` is `0s` and `main > *` has `animation-name: none`.
  - **Fonts:** `document.fonts.check('700 40px "Source Serif 4"')` and `document.fonts.check('16px Inter')` are true once fonts are ready.

- [ ] **Step 4: Read the screenshots at 375px and 1280px for every page.** Check:
  - no green remains
  - headings are serif and bold
  - approved chips are filled white

  Fix any defect and re-run the checker.

- [ ] **Step 5: Stop both servers, run the full gate, write the docs, commit**

  Run: `npm run -s typecheck && npm run -s test:unit && npm run -s build && PLAYWRIGHT_CHANNEL=chrome npx playwright test`

  Expected: all pass, and nothing is listening on ports 5173 or 18765.

```bash
git add web docs/quickstart.md README.md
git commit -m "docs: import-first start and bundled fonts; polish from browser checks"
```

## Stop conditions

- **A token pair fails 4.5:1.** Stop and report the pair and its ratio. Do not change a spec hex value silently.
- **A font download fails, or a file is not valid woff2.** Stop. Do not swap in other fonts or a CDN link.
- **A change would need a new API call or new state.** Stop: the owner asked for design elements only.
