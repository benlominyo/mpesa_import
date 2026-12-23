# Matte black finish, bundled type, quiet motion, import-first start

Status: proposed, 2026-12-23. This iteration refines `2026-12-23-ui-redesign-design.md`. That spec still holds wherever this one doesn't override it. It follows `openclaw/skills/frontend-design/SKILL.md`. Behaviour, the API and write safety are unchanged.

## Owner feedback this answers

1. **Color.** The mint accent read as M-Pesa / Safaricom green. The owner wants a **matte black finish, like a car's paint**: strong contrast between white and black.
2. **Type.** Headings should be **bolder and larger**. The fonts should be chosen deliberately, the way devlooper.ai pairs them.
3. **Motion.** Small motion like devlooper.ai's:
   - a short underline that grows under a navigation item on hover
   - navigation that eases slightly left when the page scrolls down, and back when it scrolls up
4. **Order.** Get started puts **Refresh from workbook** first. The owner imports and categorizes first, and Refresh is only needed after editing the workbook in Excel.

## Decisions taken with the owner

- **Fonts are bundled, not loaded from the web.** The app runs offline.
  - Headings: **Source Serif 4**.
  - Body and labels: **Inter**.
  - Both ship as Latin-subset variable `woff2` files, with their SIL Open Font License texts, under `web/public/fonts/`. No npm package.
- **The sidebar stays.** The devlooper motion is adapted to it; we do not switch to top tabs.
- **Architecture.** This iteration stays on Vite + TypeScript, with no framework, because fonts and motion don't need one.
  - The owner chose **Next.js for the future public landing site only**, in its own plan later.
  - The local app is not migrated.

## Reference: devlooper.ai, read from its CSS

These are the values found in its stylesheets.

- **Type:**
  - Source Serif 4, Inter, Geist Mono and JetBrains Mono
  - self-hosted through `next/font`
  - neutral near-black grounds, `#0c0c0d` to `#19191c`
- **Nav underline:**
  - `.nav-link::after` is a 1px rule at `scaleX(0)`, with `transform-origin` on the right.
  - On hover or focus-visible it becomes `scaleX(1)`, with the origin on the left, so it grows left to right and retracts to the right.
  - Transition: `.45s cubic-bezier(.32,.72,0,1)`.
- **Scroll:**
  - `.nav.is-scrolled` blurs the brand away, moving it `translate(-28px)`.
  - The links move `translateX(var(--links-x))` over `.7s` with the same easing, after a `.12s` delay.
  - The whole bar tucks up by 21px and gains a blurred backdrop.
  - Scrolling back reverses all of it.
- **Durations:** base `.3s`, move `.45s`, press `.2s`.

We borrow the mechanism and the timing. We don't copy the branding, imagery or layout.

## Visual direction

### Color

Matte black means true black-family neutrals with no hue cast. White is the action color.

| Token | Hex | Role |
|---|---|---|
| `--bg` | `#0b0b0c` | Page: matte black |
| `--surface` | `#141416` | Sidebar, panels |
| `--raised` | `#1c1c1f` | Table header, inputs, hover row |
| `--line` | `#2c2c30` | Borders |
| `--ink` | `#f4f4f2` | Primary text, and primary buttons with `--bg` text |
| `--muted` | `#a3a3a8` | Secondary text |
| `--suggest` | `#9db4ff` | Suggestions only |
| `--warn` | `#e8b75c` | Needs review, stale |
| `--danger` | `#ff8a80` | Errors |
| `--focus` | `#ffd166` | Focus ring |

- **No green.** `--action` is retired. Primary actions are white buttons with black text.
- **Approved and done.** These states use a filled white chip with black text and a ✓, so the state is carried by shape and text, not by a green.
- **Contrast.** Every text/background pair must reach at least 4.5:1. The existing test is updated to the new pairs.

### Type

| Role | Face | Weight | Size |
|---|---|---|---|
| Page title (`h1`) | Source Serif 4 | 700 | 2.5rem, line-height 1.1, letter-spacing −0.01em |
| Section heading (`h2`) | Source Serif 4 | 650 | 1.5rem |
| Sub-heading (`h3`) | Inter | 600 | 1.0625rem |
| Body | Inter | 400 | 1rem |
| Labels, buttons, nav | Inter | 500–600 | 0.9375rem |
| Help text, captions | Inter | 400 | 0.875rem |
| Amounts | Inter | 500 | tabular numerals |

- **Brand name.** "Finance" in the sidebar uses Source Serif 4 at 700 and 1.375rem.
- **Fallback stacks.** Serif: `Georgia, serif`. Sans: `system-ui, sans-serif`.
- **Loading.** Use `font-display: swap` so text is never invisible.
- **Mono face.** We don't bundle one. The skill flags mono data labels as a generic tell, and amounts read better in tabular Inter.

### Motion

The motion tokens copy the reference's timing:

| Token | Value |
|---|---|
| `--ease-fluid` | `cubic-bezier(.32,.72,0,1)` |
| `--dur-base` | `.3s` |
| `--dur-move` | `.45s` |
| `--dur-slide` | `.7s` |
| `--delay-slide` | `.12s` |

1. **Nav underline.**
   - **Where:** each sidebar link label gets a 1px `--ink` rule under the word.
   - **How it moves:** it grows from left to right on hover and on `:focus-visible`, and retracts to the right on leave, over `--dur-move` with `--ease-fluid`.
   - **Active page:** the current page keeps its left accent bar, now white, and gets no underline, so there is never two markers on one item.
   - **Elsewhere:** the same underline applies to text links in page content, such as "Import a statement".
2. **Scroll shift.**
   - **Trigger:** once the window scrolls past 48px, `body[data-scrolled]` is set. It is cleared again below 24px, a gap that stops it flickering at the edge.
   - **While scrolled:** the sidebar nav list moves `translateX(-6px)` and the brand fades to 0.6 opacity, over `--dur-slide` with `--ease-fluid` after `--delay-slide`.
   - **Scrolling back up:** reverses it.
   - **Page bar:** on wide screens a slim sticky bar fades in at the top of the main column. It shows the page title in Source Serif 4 at 1.125rem/700 over a `--bg` backdrop at 85% with an 8px blur, so the reader always knows which page they're on.
   - **Phone:** the top bar compacts its padding instead.
3. **Page enter.** When the route changes, the main content fades and rises 6px over `--dur-base`. Nothing else animates on its own.
4. **Reduced motion.** Under `prefers-reduced-motion: reduce`, every transform transition and the page-enter animation are off. State changes are instant, and the underline appears without growing.
5. **Allowed properties.** Animate only `transform`, `opacity` and `filter`. Never `transition: all`.

## Get started, import first

| Step | Title | Done when | Available | Link |
|---|---|---|---|---|
| 1 | Import a statement | `transaction_count > 0` | the API is reachable | `#import` |
| 2 | Give rows categories | rows > 0 and groups needing review = 0 | step 1 done | `#organize` |
| 3 | Read your month | never (always "Open") | step 1 done | `#analytics` |

- **Lede:** "Three steps from an empty workbook to a readable month."
- **Step 2 detail:** "Give each group of rows a Purpose, Flow, Merchant and Tags, all at once. Type a name to create a new one."
- **Refresh.** "Refresh from workbook" moves under the list, as a secondary button with the note: "Edited the workbook in Excel? Refresh so the app reads your changes." It is no longer a step.
- **Errors.** An API error shows in a page-level status line at the top of the list, not inside a step.
- **Default route.** The landing rule is unchanged: Get started while the workbook has 0 rows.

## Not in scope

- Switching to top tabs.
- New features.
- API changes.
- The Next.js landing site, which gets its own plan.
- A light theme.
- A mono font.

## Verification

- Unit and e2e tests pass.
- The token contrast test passes.
- A font test confirms every `@font-face` URL points to a committed file and that a license file sits beside each one.
- The browser checker runs on all pages at 375px and 1280px.
- Motion is checked by probing computed styles and transitions:
  - the underline's transform on hover
  - `data-scrolled` toggling on scroll, with its gap
  - motion switched off under `prefers-reduced-motion`
- Screenshots are read, using synthetic data only.
