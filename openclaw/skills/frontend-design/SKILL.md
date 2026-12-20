---
name: frontend-design
description: Use when planning or implementing a new frontend screen, redesigning an existing UI, or making visual, layout, accessibility, interaction, or interface-copy decisions.
license: Apache-2.0
homepage: https://github.com/anthropics/skills/tree/main/skills/frontend-design
user-invocable: true
---

# Frontend Design for the Local Ledger

Design interfaces that feel intentional to this product and make financial
work clear, calm, and safe. Visual distinction matters, but it must never make
transactions harder to scan, decisions harder to understand, or controls
harder to use.

## Workflow

1. **Read the brief and the current app.** Read the repository `AGENTS.md`, the
   approved design/plan, and the relevant UI and API contracts. Inspect the
   existing interface before changing it. Treat a usability fix as a fix, not
   an excuse for an unrelated redesign.
2. **Name the design job.** In a few lines, identify the audience, the main
   task, the most important information, and the state or decision that needs
   the user's attention. Use the actual product context, not generic SaaS
   assumptions. If a critical choice is not specified, state a modest
   assumption; ask only if the answer would materially change the design.
3. **Set a compact visual direction before substantial UI work.** Specify:
   - Four to six named color tokens with hex values and their roles.
   - Type choices and roles for headings, body text, labels, and financial
     numbers. Use tabular numerals for amounts where supported.
   - The page structure and alignment, with a small wireframe when it clarifies
     a meaningful layout choice.
   - A few principles that connect the look to this brief and the user's task.
4. **Check that the choices are specific.** Compare the direction with the
   brief and current product. If the palette, type, layout, or copy could be
   pasted unchanged into any generic finance dashboard, revisit the weakest
   choice. Common visual defaults include identical rounded cards everywhere,
   decorative gradients, template eyebrow labels, arbitrary monospace data
   labels, and familiar cream-plus-serif or dark-plus-neon combinations. These
   are not banned; keep them only when the brief makes them the right choice.
5. **Design states and actions, not just a screenshot.** Define how the screen
   behaves when loading, empty, invalid, stale, successful, or offline. Make
   controls stable while the user interacts, preserve unsaved edits after
   validation errors, and make each action's result clear. On this app,
   transaction classification should show what is suggested, why, and what
   remains for owner review; a model suggestion is not an approval.
6. **Build within the approved stack.** Use the framework and tools selected
   by the approved project design. Keep TypeScript as the source for browser
   logic and compile it to JavaScript. Do not introduce a framework or
   dependency solely to achieve a visual effect. Keep presentation, API access,
   and finance-domain decisions separate.
7. **Review the result against the brief.** Check the design and code against
   the usability, accessibility, responsive, privacy, and data-safety needs
   below. Remove decoration that does not help the task. If screenshot or
   browser tools are available, inspect the rendered result; otherwise state
   that visual rendering was not checked.

## Ledger-specific design requirements

- Optimize for scanning many transactions and making accurate decisions, not
  for promotional storytelling. Prioritize readable dates, descriptions,
  amounts, classification state, and review actions.
- Make Purpose, Flow, Merchant, and Tags understandable in ordinary language.
  Label required versus optional fields, explain unfamiliar terms next to the
  control, and show whether a value is suggested, selected, or approved.
- Help the user work through large batches. Support clear filtering, grouping,
  repeated suggestions, and safe bulk review when the approved feature design
  provides them. Before applying a batch, show its size, proposed changes,
  unresolved rows, and exact action. Never silently approve or write a model
  prediction.
- Keep row-level Import/Skip and owner-approval decisions visible. Use text or
  icons as well as color to communicate state.
- Use only synthetic transaction details in mockups, screenshots, UI examples,
  and test data. Do not expose real transaction text or amounts in frontend
  logs, browser storage, analytics, or public screenshots.
- Follow repository `AGENTS.md` for the local Python API, SQLite, and Excel
  boundaries. The browser does not read or write the workbook or database
  directly.

## Accessibility and interaction quality

- Use semantic HTML and programmatic labels. Associate help text and validation
  messages with their controls.
- Make every action keyboard-operable with visible focus. Do not encode status
  using color alone; maintain readable contrast and sensible zoom/reflow.
- Respect `prefers-reduced-motion`. Motion should explain a user-triggered
  state change, not decorate every element.
- On small screens, preserve the key transaction information and primary
  actions; reflow dense tables into a practical layout rather than shrinking
  text until it is unreadable.
- Provide loading, no-results, success, and actionable error messages. Keep
  wording concise and consistent with the action labels.

## Interface writing examples

Use user language and say exactly what will happen. For example, with synthetic
data:

- Suggestion: “Possible match: Groceries (62%). Review before applying.”
- Error: “Could not stage 3 rows because one Purpose is inactive. Fix the
  highlighted rows and try again.”
- Empty state: “No transactions to review. Import a statement to create a
  review batch.”

Keep the same verb through the flow: if the button says “Apply reviewed rows,”
the success message should confirm that those rows were applied. Avoid vague
buttons such as “Submit” when a more precise action name is available.

## Adaptation provenance

This OpenClaw skill is adapted from Anthropic's `frontend-design` skill under
Apache License 2.0. The original skill focuses on distinctive visual
direction, typography, layout, restraint, accessibility, and deliberate UI
copy. This version rewrites that process for the local finance ledger and adds
its product-specific review, privacy, and API boundaries. It does not require
any particular frontend framework.

- Original skill: https://github.com/anthropics/skills/blob/main/skills/frontend-design/SKILL.md
- License text: [LICENSE.txt](LICENSE.txt)
