# Web app redesign: sidebar shell, dark ledger theme, guided start

Status: proposed, 2026-12-23. Follows `openclaw/skills/frontend-design/SKILL.md`, the repo skill AGENTS.md requires before a redesign. Behaviour, API and write safety are unchanged; this is presentation, navigation and first-run guidance.

## Design job

- **Audience.** The owner, a single person working locally, and later other people the owner shares the tool with. Most are not developers.
- **Main task.** Bring M-Pesa statements in, give rows meaning (Purpose, Flow, Merchant, Tags), correct mistakes, and read the month.
- **Most important information.**
  - What still needs a decision, with counts.
  - Transaction rows: date, description, amount, state.
  - Whether the index is current.
- **What needs attention.** Rows awaiting review, a stale index, an unreachable API, and the first run, when the workbook is empty and every dropdown is blank. The empty workbook is the problem the owner actually hit.

Today the app is a top bar, a row of tab links and light pages. It reads as an unfinished form. A new user can't tell where to start.

## References and what was taken from them

- **The owner's PNG ("Anatomy of a SaaS landing page"):** a near-black ground, slightly lighter panels, thin borders, white text, one restrained accent, generous spacing and a clear order of sections. We take the color direction and spacing. The landing-page sections themselves (hero, pricing, testimonials) are out of scope.
- **aitmpl.com.** Its source is the `dashboard/` app in `github.com/davila7/claude-code-templates`: `Sidebar.astro`, `global.css`, `icons.ts`.
  - **Taken (structure):**
    - a 220px sidebar with labelled groups
    - items padded 8px 12px at a 4px radius
    - an active item marked by a raised background, a 4px accent bar on its left edge and an accent-colored icon
    - count badges as small bordered chips (4px radius, 2px 8px padding)
    - 18px hand-drawn line icons (stroke 1.5, 24-unit viewBox)
    - below 768px, the sidebar slides in from the left over a dimmed overlay, opened by a top-bar button
  - **Not taken:**
    - its terracotta accent `#d57455`, which the design skill flags as a generic tell
    - its all-caps monospace group labels, which both skills advise against
    - Geist from Google Fonts, because this app runs offline and loads no remote assets

## Visual direction

### Color tokens

| Token | Hex | Role |
|---|---|---|
| `--bg` | `#0f1412` | Page ground: charcoal with a faint green cast (money, not "tech") |
| `--surface` | `#171e1b` | Sidebar and panels |
| `--raised` | `#1f2824` | Table header, inputs, hover row |
| `--line` | `#2e3a35` | Borders and rules |
| `--ink` | `#e8eee9` | Primary text |
| `--muted` | `#9aa8a1` | Secondary text, help text |
| `--action` | `#7fd1a8` | Primary buttons (text on it uses `--bg`), "done" and "approved" states |
| `--suggest` | `#8fb3ff` | Rule or model suggestions. Never used for decisions. |
| `--warn` | `#f0b660` | Needs review, stale, blocked |
| `--danger` | `#ff8a80` | Errors |
| `--focus` | `#ffd166` | Focus ring; yellow stays visible on every surface |

- **Contrast.** Every text/background pair used must reach at least 4.5:1, and a test enforces it.
- **Meaning beyond color.** State is never shown by color alone. Every chip carries text, and an icon where one helps.

### Type

- **Font.** The system UI stack: offline, no font files, no dependency.
- **Personality.** It comes from the numerals and the layout. Amounts use `font-variant-numeric: tabular-nums` and are right-aligned. An expense shows a leading minus sign, an income a plus sign, plus color.
- **Scale.** 0.875rem labels and help, 1rem body, 1.25rem section headings, 1.75rem page title. Weights are 400 and 600 only.
- **Case.** Sentence case everywhere, with no all-caps eyebrows.

### Layout

```
┌──────────────┬─────────────────────────────────────────────┐
│ Finance      │ Ledger                         [Search  ]   │
│ ● Index ok   │ Your transactions. Edit a row to fix it.    │
│ [Refresh]    │ ┌─────────────────────────────────────────┐ │
│              │ │ Date  Description        Purpose  Amount│ │
│ Get started  │ │ ...                                     │ │
│ ─ Work       │ └─────────────────────────────────────────┘ │
│  ⤓ Import    │                                             │
│  ◫ Organize 12│                                            │
│  ≡ Ledger 340│                                             │
│ ─ Insight    │                                             │
│  ◔ Analytics │                                             │
└──────────────┴─────────────────────────────────────────────┘
```

- **Sidebar.** Fixed at 220px, on `--surface` with a 1px `--line` right border.
  - **Contents, in order:** the app name, the index status (dot plus text), the Refresh button, a "Get started" link, then the labelled groups **Work** (Import, Organize, Ledger) and **Insight** (Analytics).
  - **Group headings:** sentence case, `--text-sm` at weight 600, `--muted`.
  - **Items:** padding 8px 12px, 4px radius, an 18px inline SVG icon (`aria-hidden`), then the text.
  - **Active item:** `--raised` background, weight 600, a 4px × 24px `--action` bar on the left edge, and the icon in `--action`.
  - **Hover:** `--raised` background.
- **Badges.**
  - **Organize:** the number of groups that need review.
  - **Ledger:** the transaction count.
  - Each badge also gets an accessible text, for example "12 groups need review".
  - Badges are bordered chips: `--raised` background, 1px `--line` border, 4px radius, 2px 8px padding, `--text-sm` at weight 600, tabular numerals. The Organize badge uses `--warn` text, because it means "look at this".
- **Main column.** Content is left-aligned with a maximum width of 72rem. Every page opens with the same header: an `h1` title, a one-sentence lede saying what the page is for, and an optional primary action.
- **Narrow screens (below 48rem).**
  - A top bar shows the app name and a **Menu** button (`aria-expanded`).
  - The sidebar becomes an off-canvas panel. It slides in from the left over a dimmed overlay, and the page stops scrolling while it's open.
  - The panel closes on: tapping the overlay, choosing a link, Escape, or widening past 48rem.
  - The slide is instant under `prefers-reduced-motion`.
  - Tables reflow into stacked rows, each cell labelled.
  - The page never scrolls sideways.

### Principles

1. **Decisions first.** What needs the owner, and how many, is visible from anywhere in the sidebar.
2. **One accent.** Mint means "do" or "done". Blue means "suggested". Amber means "look at this". Nothing else is colored.
3. **Quiet chrome, loud numbers.** Borders are thin and the panels plain. The rows and amounts carry the weight.

Self-check against generic defaults:
- **Dark ground.** The palette is a "dark plus one bright accent" scheme. That's a known default, kept because the owner's brief asks for it. To make it specific to this app, the ground is green-cast rather than neutral black, the accent is a soft mint tied to money, and there are two semantic colors (suggest, warn) rather than one neon.
- **Plain panels.** Cards are avoided. Panels are flat and differ in role, not identical rounded tiles.

## D1. The app shell

- **Replaces.** The sidebar layout replaces the header, tab-link row and main area.
- **Routing.** Hash routes and page ids stay as they are (`#ledger`, `#import`, `#organize`, `#analytics`), and `#start` is added. Bookmarks and tests keep working.
- **Skip link.** A "Skip to content" link targets the main area.
- **Default route.** The default route (empty hash) is `#start` while the index has 0 transactions, and `#ledger` after that.

## D2. Get started page

A numbered checklist; the numbers are earned, because the steps are a real sequence. Each step shows done or not-done as text and an icon, a one-line explanation, and a link to the page that does it.

| Step | Done when | Link |
|---|---|---|
| 1. Load your workbook | Index status is current | Refresh button |
| 2. Import a statement | `transaction_count > 0` | `#import` |
| 3. Give rows meaning | Groups needing review = 0 and `transaction_count > 0` | `#organize` |
| 4. Read your month | Always available once step 2 is done | `#analytics` |

The page also explains, in two sentences, that Purpose, Flow, Merchant and Tags start empty and are created by typing a name, which is the problem the owner hit with blank dropdowns. It also points to the read-only R dashboard for Trends.

## D3. Consistent pages

All four pages share:
- the page header (D1)
- state messages: loading, empty and error use one status component with the same tones
- button styles: primary, secondary and quiet
- status chips: Approved, Pending review, Suggested, Duplicate?, Needs review, each with a text label

Existing copy and controls keep their names, so the action verbs stay the same (Check, Apply, Save decisions). Empty states say what to do next, for example: "No transactions yet. Import a statement to add rows."

## D4. Tables

- **Header and numerals.** Sticky header row, tabular numerals, right-aligned amounts with a sign.
- **State cells.** The Purpose and Review cells use the status chips.
- **Rows.** Rows are at least 2.5rem tall.
- **Narrow screens.** Below 48rem each row becomes a stacked block, and every value carries its column label (`data-label`).

## Not in scope

- New features.
- API changes.
- A light theme. Tokens are centralised so one can be added later.
- Global search across pages.
- The marketing landing page from the PNG.
- Changes to the R dashboard.

## Verification

- The unit and e2e suites pass.
- A token contrast test passes.
- The senior-frontend browser checker (`check_ui.mjs`) runs against every page at 375px and 1280px: no console errors, no horizontal overflow, no unlabeled controls, and a visible focus on each Tab stop.
- Screenshots are read, not just produced.
- Screenshots and fixtures use synthetic data only.
