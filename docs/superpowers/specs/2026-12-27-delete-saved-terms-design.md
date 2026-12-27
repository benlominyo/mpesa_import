# Delete saved terms: design

Approved by the owner on 2026-12-27.

**Why:** mistyped terms such as "tar" (a Flow) and "safa" (a Merchant) are stuck in the dropdowns. The owner wants to delete saved Purposes, Flows, Merchants and Tags freely, so the fields offer only real choices.

## What the owner sees

A **Saved terms** section on the Organize page, closed until opened. It lists one kind at a time, with a **Only unused** checkbox. Each term shows how many ledger rows use it and has a **Delete** button.

- Delete always asks once, and says how many rows change.
- **A term in use can be deleted.** Its rows lose only that value. Rows that lose their Purpose go back to "Needs labels".
- **A Merchant's matching rules are deleted with it**, so it is no longer suggested.
- **A Purpose with sub-categories cannot be deleted** until they are gone, so one click never removes a branch.
- The confirmation says to apply an open import review first, because any workbook change makes that review out of date.
- **Prevention:** Apply no longer saves a new term that no row uses.

**Not included:** rename, merge, undo from the app, and deleting several terms at once.

## Persistence

- **Source of truth:** the Excel workbook, as today. SQLite is only rebuilt from it afterwards. There is no second write path.
- **Writes:** the term's row, its label links and its Merchant rules go in one `guarded_workbook_write`: writer lock, fingerprint check, backup, temporary copy, validation, atomic swap.
- **Verification:** before the swap, everything else must read back unchanged: transactions, other terms, other labels and other rules.
- **Conflict:** if the workbook changed after the list loaded, nothing is written and the list reloads.
- **Recovery:** restore the backup in `backups/<workbook name>/`, next to the workbook.
- **Audit log:** the kind of term and the number of rows changed, never the name.

## Approaches

1. **A list on Organize (chosen).** One place, one write path, and it shows which terms are unused.
2. **A delete button inside each field's dropdown.** Closest to where the typo is seen, but on Import it would make the open review out of date. A button inside a list option also cannot be reached properly with a screen reader.
3. **Require a replacement for a term in use.** Rows stay labelled, but every delete takes an extra step. The owner asked to delete freely.
