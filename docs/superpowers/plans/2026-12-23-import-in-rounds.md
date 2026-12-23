# Import in Rounds Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let the owner import a statement in rounds: approve and apply a few rows, leave the rest out, then continue with the left-out rows. By then the classifier has retrained on the applied rows and suggests values for them.

**Architecture:** A new per-row `left_out` flag travels the same path as the duplicate Skip. It goes from the web state, through `AssignmentDecision`, `ImportDecision` and `ChangePreview.left_out_indexes`, and into the apply plan. There, left-out rows are not written and need no Purpose or duplicate choice. Continue re-sends the same statement `File` that the page keeps in memory. The new preview retrains the model. It sets Skip by default on rows that are already in the ledger: duplicate evidence `receipt` or `transaction id`.

**Tech Stack:** Python 3 (FastAPI, Pydantic v1, openpyxl), TypeScript + Vite, Vitest/jsdom, Playwright.

**Spec:** No separate spec document. The spec is the agreed design in the conversation of 2026-12-23. Its requirements are restated here:
- R1: The owner can apply only the rows they approved. Every other row is left out and is not written.
- R2: Left-out rows need no Purpose and no duplicate choice.
- R3: The Import page has "Import only selected rows", "Include all rows" and a per-row "Leave out for now" toggle.
- R4: The summary shows a "Left out for later" count. The Apply dialog states how many rows are left out.
- R5: After an Apply that left rows out, "Continue with the left-out rows" re-previews the same statement without a new upload.
- R6: On any preview, rows already in the ledger (duplicate evidence `receipt` or `transaction id`) start as Skip.
- R7: Suggestions stay suggestions. Nothing is approved without the owner.

## Global Constraints

- Tests and fixtures use synthetic data only. Never read, print or commit real statements or workbook rows.
- The workbook stays the canonical ledger. Keep the write chain unchanged: preview → approval → fingerprint check → writer lock → temporary workbook → replace, with backup.
- Pydantic v1 syntax in `finance_workflow/api/schemas.py`.
- The statement `File` is held only in a page variable. It is never put in browser storage.
- `finance_workflow/api/openapi.json` is edited by hand, in the file's existing formatting. Never re-dump it with `json.dumps`. Then run `cd web && npm run generate:api-types`.
- Copy: "Leave out for now", "Import only selected rows", "Include all rows", "Left out for later", "Continue with the left-out rows".

## Review Focus

1. A left-out duplicate candidate with no Import/Skip choice must not block Apply. Task 1 test `test_left_out_duplicate_needs_no_choice`.
2. A preview where every row is left out or skipped must not apply. Task 1 test `test_all_rows_left_out_cannot_apply`.
3. A row that was left out, then included again, keeps its approved values. It must not send `owner_approved` together with `left_out`. Task 2 test `decisionsFor never sends an approved left-out row`.
4. Continue after a lost Apply result (`unknown_result`) must not be offered. The owner checks the ledger first. Task 3 test `continue is offered only after a confirmed apply with left-out rows`.
5. Auto-Skip must not touch a fuzzy `date` duplicate. Only `receipt` and `transaction id` evidence prove the row is in the ledger. Task 2 test `only ledger evidence starts as Skip`.

---

### Task 1: API and domain accept left-out rows

**Files:**
- Modify: `finance_workflow/models.py` (`ImportDecision`, `ChangePreview`)
- Modify: `finance_workflow/operations.py` (`resolve_import_decisions`; the apply-plan function around line 505 that builds `skipped_indexes`)
- Modify: `finance_workflow/api/schemas.py` (`AssignmentDecision`, `ImportRow`, `ApplyResponse`)
- Modify: `finance_workflow/api/services.py` (`resolve`, `_is_can_apply`, `preview_response`, `apply`)
- Modify: `finance_workflow/api/openapi.json`, `web/src/api/types.ts` (regenerated)
- Test: `tests/test_api/test_import_review.py`

**Interfaces:**
- Produces:
  - `ImportDecision.left_out: bool = False`
  - `ChangePreview.left_out_indexes: frozenset[int] = frozenset()`
  - API `AssignmentDecision.left_out: StrictBool = False`
  - API `ImportRow.left_out: bool`
  - API `ApplyResponse.left_out_count: conint(ge=0)`
  - In `ApplyResponse`, `included_count` = rows − skipped − left out. `skipped_count` stays duplicate skips only.

- [ ] **Step 1: Write the failing tests** in `tests/test_api/test_import_review.py`. Reuse `_client`, `_create_preview` and the two-row `_preview` (row 0 is a duplicate candidate `import-row-1`; row 1 is `import-row-2`). Add a helper `_decide(client, body, decisions)` that PUTs `/decisions` and returns the response.

```python
def _row(tx, **patch):
    base = {"transaction_id": tx, "purpose_leaf_id": None, "flow_id": None, "tag_ids": [],
            "merchant_id": None, "owner_approved": False, "duplicate_decision": None}
    return {**base, **patch}

def test_left_out_duplicate_needs_no_choice(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch); body = _create_preview(client)
    r = _decide(client, body, [_row("import-row-1", left_out=True),
                               _row("import-row-2", purpose_leaf_id="purpose_food", owner_approved=True)])
    assert r.status_code == 200
    assert r.json()["rows"][0]["left_out"] is True
    assert r.json()["can_apply"] is True
    applied = client.post(f"/api/v1/imports/{body['preview_id']}/apply", json={
        "confirmed": True, "source_fingerprint": body["source_fingerprint"],
        "taxonomy_fingerprint": body["taxonomy_fingerprint"]}).json()
    assert (applied["included_count"], applied["skipped_count"], applied["left_out_count"]) == (1, 0, 1)
    descriptions = {t.description for t in read_snapshot(tmp_path / "ledger.xlsx").transactions}
    assert "Synthetic included purchase" in descriptions
    assert "Synthetic imported purchase" not in descriptions

def test_left_out_row_with_approval_is_rejected(tmp_path, monkeypatch):
    # 422 invalid_decision, message "A left-out row cannot also receive an approved assignment or a duplicate choice."
    ...  # row 2: left_out=True, owner_approved=True, purpose_food → 422

def test_all_rows_left_out_cannot_apply(tmp_path, monkeypatch):
    ...  # both rows left_out=True → 200, can_apply False

def test_left_out_flag_is_cleared_when_resent_false(tmp_path, monkeypatch):
    ...  # save row 1 left_out=True, then save again with left_out=False → rows[0]["left_out"] is False
```

Also add `"left_out": False` handling: existing tests send no `left_out` key and must keep passing (the default is False).

- [ ] **Step 2: Run the tests to see them fail**

Run: `.venv/bin/pytest tests/test_api/test_import_review.py -k left_out -v`
Expected: FAIL. The response has no `left_out` key, or a 422 for the extra field.

- [ ] **Step 3: Implement**
  - `resolve_import_decisions`: start from `set(preview.left_out_indexes)`. For each decision with a resolvable index, add the index when `left_out` is true and discard it otherwise. Return the set as `left_out_indexes` on the new `ChangePreview`.
  - Apply plan in `operations.py`: in the duplicate loop, skip candidates whose `proposal_index` is in `left_out_indexes` (they are not invalid). Exclude left-out rows from `unreviewed_duplicate_rows` and `unresolved_duplicates`. Use `skipped_indexes | left_out_indexes` to build `applicable_rows`. Every other `ChangePreview(...)` constructor in `operations.py` that copies a preview must carry `left_out_indexes` through.
  - `duplicate_review_complete` becomes true when every candidate is decided or left out. A preview with only a left-out duplicate must not be blocked by its `duplicate_review_required` issue.
  - `services.resolve`: if `decision.left_out and (decision.owner_approved or decision.duplicate_decision is not None)`, raise 422 `invalid_decision` with the message from Step 1. Pass `left_out` into `ImportDecision`.
  - `_is_can_apply`: rows in `left_out_indexes` count as skipped, and their duplicate entries need no decision.
  - `preview_response`: `left_out=index in preview.left_out_indexes`.
  - `apply`: `left_out_count=len(left_out_indexes)`. Compute `included_count` as rows − duplicate skips − left out. Do not count a row twice.
  - `openapi.json`: add `left_out` (boolean, default false, not required) to `AssignmentDecision`. Add `left_out` (boolean, required) to `ImportRow`. Add `left_out_count` (integer, minimum 0, required) to `ApplyResponse`. Then run `cd web && npm run generate:api-types`.

- [ ] **Step 4: Run the tests to see them pass**

Run: `.venv/bin/pytest tests/test_api/test_import_review.py tests/test_api/test_contract.py -v`
Expected: PASS. Fix the contract test if it pins the schema field lists.

- [ ] **Step 5: Run the full suite, then commit**

Run: `.venv/bin/pytest -q`
Expected: all pass (baseline 404 passed, 3 skipped, plus the new tests).

```bash
git add finance_workflow tests/test_api/test_import_review.py web/src/api/types.ts
git commit -m "feat(import): left-out rows are not written and need no decision"
```

---

### Task 2: Import state and table support leaving rows out

**Files:**
- Modify: `web/src/features/import/import_state.ts`
- Modify: `web/src/features/import/bulk_review.ts` (`isUnresolved`, `decisionsFor`, `reviewCounts`)
- Modify: `web/src/features/review/review_state.ts` (`buildImportDecision`)
- Modify: `web/src/features/import/import_table.ts` (per-row toggle)
- Modify: `web/tests/import_fixtures.ts` (`row()` default `left_out: false`), `web/tests/import_state.test.ts`, `web/tests/bulk_review.test.ts`

**Interfaces:**
- Consumes: `ImportRow.left_out`, `AssignmentDecision.left_out`, `ApplyResponse.left_out_count` (Task 1).
- Produces:
  - `RowChoice.leftOut: boolean`
  - `setLeftOut(state: ImportReviewState, ids: Iterable<string>, leftOut: boolean): ImportReviewState`
  - `importOnlySelected(state: ImportReviewState): ImportReviewState` throws `"Select the rows to import first."` when nothing is selected
  - `includeAll(state: ImportReviewState): ImportReviewState`
  - `reviewCounts(...)` gains `leftOut: number`
  - `buildImportDecision(rowId, values, approved, leftOut = false)`
  - `RowHandlers.onLeaveOut(id: string, leftOut: boolean): void`

- [ ] **Step 1: Write the failing tests** (Vitest, using `row()` and `preview()` from `import_fixtures.ts`):
  - `import_state.test.ts` › `only ledger evidence starts as Skip`: build rows with `duplicate_evidence` set to `["receipt"]`, `["transaction id"]` and `["date", "expense"]`, all with `duplicate_candidate: true` and `duplicate_decision: null`. `createImportState` gives `duplicate` `"skip"`, `"skip"` and `null`.
  - `import_state.test.ts` › `importOnlySelected leaves out every unselected, unskipped row`: 3 rows, select `a`. Then `leftOut` is false on `a`, true on `b` and `c`, and the phase is `"editing"`. A skipped duplicate stays skipped and is not marked left out.
  - `import_state.test.ts` › `importOnlySelected with no selection throws`: the error is `"Select the rows to import first."`.
  - `import_state.test.ts` › `includeAll clears every leftOut`.
  - `import_state.test.ts` › `createImportState reads left_out from the preview`.
  - `bulk_review.test.ts` › `a left-out row is not unresolved and is counted as left out`: `reviewCounts` gives `{ included: 1, leftOut: 1, unresolved: 0 }` for one approved row and one left-out row.
  - `bulk_review.test.ts` › `decisionsFor never sends an approved left-out row`: approve `a`, then leave it out. The decision has `left_out: true`, `owner_approved: false` and `duplicate_decision: null`. Include it again: `owner_approved: true`, with the Purpose kept.
  - `import_state.test.ts` › `onApplyResult message names left-out rows`: `{ included_count: 2, skipped_count: 1, left_out_count: 3 }` gives `"Applied 2 rows to the workbook, skipped 1 and left out 3 for later."`

- [ ] **Step 2: Run the tests to see them fail**

Run: `cd web && npx vitest run tests/import_state.test.ts tests/bulk_review.test.ts`
Expected: FAIL (`setLeftOut`/`importOnlySelected` not exported, `leftOut` undefined).

- [ ] **Step 3: Implement**
  - `createImportState`: `leftOut: row.left_out`. When `row.duplicate_decision === null` and `row.duplicate_evidence` includes `"receipt"` or `"transaction id"`, start `duplicate` as `"skip"`.
  - The setters go through `assertEditable` and `edited`. `importOnlySelected` leaves skipped duplicates as they are.
  - `isUnresolved`: a left-out row returns false. `reviewCounts`: a left-out row counts in `leftOut` only, not in `included` or `skipped`.
  - `decisionsFor`: for a left-out row send `owner_approved: false`, `duplicate_decision: null` and `left_out: true`. Otherwise send what is sent today, plus `left_out: false`.
  - The `onApplyResult` message uses the format from Step 1. When `left_out_count` is 0, keep today's text: `"Applied N rows to the workbook and skipped M."`.
  - `import_table.ts`: add a checkbox labelled `Leave out for now` to each row and wire it to `onLeaveOut`. In `sync`, toggle the class `left-out`, disable the form and the approve box, and set the state text to `"Left out: not imported this time. Continue brings it back."` with `data-tone="muted"`. The checkbox is disabled when `locked`.

- [ ] **Step 4: Run the tests to see them pass**

Run: `cd web && npx vitest run && npm run typecheck`
Expected: all pass (baseline 204), typecheck clean.

- [ ] **Step 5: Commit**

```bash
git add web/src web/tests
git commit -m "feat(web): leave import rows out for a later round"
```

---

### Task 3: Import page actions, Continue, and the two-round e2e

**Files:**
- Modify: `web/src/features/import/import_page.ts`
- Modify: `web/src/styles/*.css` (only if `.left-out` needs the same muted style as `.skipped`; reuse that rule's selector)
- Test: `web/tests/import_page.test.ts`, `web/e2e/import-review.spec.ts`
- Modify: `docs/quickstart.md` (one short "Import in rounds" paragraph)

**Interfaces:**
- Consumes: `importOnlySelected`, `includeAll`, `setLeftOut`, `reviewCounts().leftOut`, `RowHandlers.onLeaveOut` (Task 2).

- [ ] **Step 1: Write the failing tests**
  - `import_page.test.ts` › `import only selected rows leaves the rest out`: select one row and click `Import only selected rows`. The counts show `Left out for later` with value `2`, and the Apply button reads `Apply 1 reviewed row`.
  - `import_page.test.ts` › `continue is offered only after a confirmed apply with left-out rows`. Three cases:
    - An applied result with `left_out_count: 2`: a button `Continue with the 2 left-out rows` is visible.
    - `left_out_count: 0`: no such button.
    - A lost result (`apply` rejects with `TypeError`): no such button.
  - `import_page.test.ts` › `continue re-sends the same file and filters to rows needing a decision`. After Continue, the fake client's `createPreview` is called a second time with the same `File` object. The filter `#row-filter` value is `"unresolved"`.
  - `import-review.spec.ts` › `import in two rounds`:
    - Round 1: open the preview and Skip `Synthetic groceries`. Approve `Synthetic market stall` with Purpose `Household › Transport`. Select only that row and click `Import only selected rows`. Save, then apply. The status reads `Applied 1 row to the workbook, skipped 1 and left out 1 for later.`
    - Round 2: click `Continue with the 1 left-out row`. `Synthetic market stall` shows `Skipped: this row will not be imported.`. The fixture workbook has no Receipt No column, but the ID built from receipt `E2E2` is stable, so the row comes back with `transaction id` evidence. Approve `Synthetic bus fare` and Skip `Synthetic groceries`. Save, then apply. The status reads `Applied 1 row to the workbook and skipped 2.`

- [ ] **Step 2: Run the tests to see them fail**

Run: `cd web && npx vitest run tests/import_page.test.ts`
Expected: FAIL (no `Import only selected rows` button).

- [ ] **Step 3: Implement in `import_page.ts`**
  - Batch section: add `Import only selected rows` (calls `importOnlySelected`) and `Include all rows` (secondary, calls `includeAll`). Both are disabled when `locked`.
  - Counts: add `["Left out for later", c.leftOut]` after `Skipped duplicates`.
  - Apply dialog: add the line `` `${c.leftOut} left out for later.` `` when `c.leftOut > 0`.
  - `applyNote` text while staged and not applicable: `"Apply stays off until every included row has an approved Purpose and every duplicate has Import or Skip. Leave out rows you want to do later."`
  - Table handler: `onLeaveOut: (id, v) => update((s) => setLeftOut(s, [id], v))`.
  - Keep `let statement: File | null`. Set it on submit, before `upload.reset()`. Replace the "Drop the file reference" comment with `// shortcut: the File is kept in memory (never storage) so Continue can re-preview it; cleared on the next upload.`
  - After `runApply`, if `state.phase === "applied"` and the apply response's `left_out_count > 0`, show a button `` `Continue with the ${n} left-out ${n === 1 ? "row" : "rows"}` `` in the summary. Thread the count from `runApply`'s result, for example by storing `leftOutAfterApply` on the state in `onApplyResult`.
  - On click, fetch `client.taxonomy()` again, then `client.createPreview(statement)`. Call `showReview(createImportState(preview), taxonomy)` and set `filter = "unresolved"`. Say `` `Preview ready: ${n} rows need a decision. Rows already in the ledger are set to Skip.` `` with `n` from `reviewCounts().unresolved`. On error, use the same message path as the upload handler.
  - `docs/quickstart.md`: add a paragraph. Approve about 10 rows across 2–3 Purposes, with a Merchant on repeat payees. Click Import only selected rows, apply, then Continue. Suggestions appear once at least 2 Purposes are in the ledger and the model is 75% or more sure.

- [ ] **Step 4: Run all web checks**

Run: `cd web && npx vitest run && npm run typecheck && npm run build && PLAYWRIGHT_CHANNEL=chrome npx playwright test`
Expected: all pass (baselines: 204 unit, 17 e2e, plus the new tests).

- [ ] **Step 5: Commit**

```bash
git add web docs/quickstart.md
git commit -m "feat(web): import only selected rows and continue with the rest"
```

---

## Final checks

Run: `.venv/bin/pytest -q && cd web && npm run check:api-types`
Expected: pytest all pass. `check:api-types` exits 0 once `types.ts` is committed.
