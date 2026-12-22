# Classification Entry Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The owner can type a Purpose, Flow, Merchant or Tag (choosing an existing one or creating a new one) during import review, and can label rows already in the ledger, grouped by identical description, with model suggestions per group.

**Architecture:** New entries are drafts with browser-made opaque IDs. They travel with the change that uses them and are appended to the Taxonomy or Merchants table inside the same guarded write. That write is one shared skeleton (`guarded_write.py`), extracted from `apply_preview`. It is used by import apply and by the new ledger label-change operation. A stateless `POST /api/v1/ledger/changes` (`check` or `apply`) and a `GET /api/v1/ledger/groups` expose this to a new Organize page. A reusable combobox replaces the native selects.

**Tech Stack:** Python 3.10+, openpyxl, FastAPI + Pydantic v1, scikit-learn (existing). TypeScript 5.9 without a framework, Vite, Vitest + jsdom, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-22-classification-entry-design.md` (decisions D1–D5 and the validation-code table are cited below by ID).

## Global Constraints

- `finance_workflow` stays the only workbook writer. No write may bypass the fingerprint check, `writer_lock`, backup, temporary-workbook round-trip validation and `os.replace`.
- Excel is canonical. Do not drop or reorder columns, tables, formulas or validations. Taxonomy headers stay `("Label ID", "Dimension", "Display Name", "Parent ID", "Active")` and Merchants headers stay `("Merchant ID", "Display Name", "Active")`.
- Draft ID pattern, exactly: `^(purpose|flow|tag|merchant)-[0-9a-f]{32}$`. At most 200 drafts per request, at most 5000 label changes per request.
- Display names: trimmed, 1–120 chars, no control characters, must not start with `=`, `+`, `-` or `@`.
- Label changes write `assignment_method="manual"` and `review_status="owner-approved"`. Suggestions are never written.
- Contract: `finance_workflow/api/openapi.json` is edited by hand. Bump `info.version` and `API_VERSION` together to `0.3.0`. `web/src/api/types.ts` comes only from `npm run generate:api-types`.
- Issue messages come from a fixed table keyed by code. Never put descriptions, names or amounts in messages, logs or console output.
- Tests use synthetic workbooks only (`tests/fixtures/workbooks.py`). Never open `data/workbooks/*.xlsx` in tests.
- Python test command prefix: `.venv/bin/python -m pytest`. Web commands run in `web/`.

## Review Focus

1. **New Purpose under a leaf that already has transactions.** Expect `parent_has_labels` and no write. Without this, the old labels become `purpose_not_leaf` and every later write is blocked. Test: Task 2.
2. **A name such as `=HYPERLINK(...)` or `+254...`.** Expect `invalid_name`. openpyxl would otherwise store it as a formula. Test: Task 2.
3. **The same name typed again with different case or spaces** (`groceries ` against `Groceries`). The combobox offers the existing entry and no Create option, and the server rejects a duplicate draft. Tests: Task 2 and Task 7.
4. **The workbook changes between loading Organize and pressing Apply** (Excel save, or an import applied in another tab). Expect 409 `stale_change`, the owner's choices kept on screen, and a reload prompt. Tests: Task 6 and Task 9.
5. **Relabelling a row that already has Purpose, Flow and two Tags.** The old rows are replaced, not added to, and a deselected Tag disappears. The workbook stays valid on the next read. Test: Task 4.

---

### Task 1: Extract the guarded write skeleton

Safe refactor: behaviour does not change. Existing `tests/test_workbook_operations.py` and `tests/test_api/` must pass before and after.

**Files:**
- Create: `finance_workflow/guarded_write.py`
- Modify: `finance_workflow/operations.py` (`apply_preview`, `_validate_swap_and_log`; move `_append_table_rows` out)
- Test: `tests/test_guarded_write.py`

**Interfaces:**
- Produces:
  - `append_table_rows(workbook, sheet_name: str, table_name: str, headers: Sequence[str], rows: Sequence[Mapping[str, object]]) -> None`. This is `_append_table_rows`, moved as-is and made public. `operations.py` imports it.
  - `guarded_workbook_write(workbook_path: Path, source_fingerprint: str, *, write: Callable[[Path, Path], None], verify: Callable[[WorkbookSnapshot], list[ValidationIssue]], audit: Mapping[str, object]) -> ApplyResult`. `write(source, temp)` writes the changed workbook to `temp`. `verify(post_snapshot)` returns extra blocking issues. The function does: lock, re-check the fingerprint, back up, create the temp file, `write`, `read_snapshot(temp)` plus `validate_excel_classification` errors plus `verify`, then `os.replace` and an audit-log line (`audit` merged into `{"timestamp", "result": "success"}`).
  - The backup directory, temp-file prefix and audit path stay exactly as `apply_preview` has them today.

- [ ] **Step 1: Run the current suites to record a green baseline**

Run: `.venv/bin/python -m pytest tests/test_workbook_operations.py tests/test_api -q`
Expected: all pass. Record the count.

- [ ] **Step 2: Write failing tests**

```python
def test_guarded_write_rejects_stale_fingerprint(tmp_path):
    wb = create_supported_workbook(tmp_path / "w.xlsx")
    result = guarded_workbook_write(wb, "0" * 64, write=lambda s, t: shutil.copy2(s, t), verify=lambda snap: [], audit={})
    assert not result.success and result.issues[0].code == "stale_fingerprint"

def test_guarded_write_keeps_original_when_verify_fails(tmp_path):
    wb = create_supported_workbook(tmp_path / "w.xlsx"); before = workbook_fingerprint(wb)
    fp = read_snapshot(wb).fingerprint_sha256
    result = guarded_workbook_write(wb, fp, write=lambda s, t: shutil.copy2(s, t),
        verify=lambda snap: [ValidationIssue("x", "x")], audit={})
    assert not result.success and workbook_fingerprint(wb) == before
    assert not list(wb.parent.glob(".finance-preview-*"))

def test_guarded_write_replaces_and_backs_up(tmp_path): ...
    # write appends one Taxonomy row via append_table_rows; assert success, backup file exists,
    # read_snapshot(wb).taxonomy_nodes contains the new node
```

- [ ] **Step 3: Run them and confirm they fail**

Run: `.venv/bin/python -m pytest tests/test_guarded_write.py -q`
Expected: FAIL, `ModuleNotFoundError: finance_workflow.guarded_write`.

- [ ] **Step 4: Implement `guarded_write.py`**

Rewrite `apply_preview` as: confirmation check, then `_validate_apply_request`, then `guarded_workbook_write`. Pass a `write` closure over `_write_temporary_workbook` and a `verify` closure holding the label and alias round-trip checks now in `_validate_swap_and_log`. Delete `_validate_swap_and_log`. Keep the `write_failed` message and the `backup_path` semantics.

- [ ] **Step 5: Run the new tests and the baseline**

Run: `.venv/bin/python -m pytest tests/test_guarded_write.py tests/test_workbook_operations.py tests/test_api -q`
Expected: all pass, with the same baseline count plus 3.

- [ ] **Step 6: Commit**

```bash
git add finance_workflow/guarded_write.py finance_workflow/operations.py tests/test_guarded_write.py
git commit -m "refactor(workbook): share one guarded write skeleton"
```

### Task 2: Taxonomy drafts domain

**Files:**
- Create: `finance_workflow/taxonomy_additions.py`
- Test: `tests/test_taxonomy_additions.py`

**Interfaces:**
- Consumes: `append_table_rows` (Task 1).
- Produces:
  - `@dataclass(frozen=True) class TaxonomyAdditions: nodes: tuple[TaxonomyNode, ...] = (); merchants: tuple[Merchant, ...] = ()`. New nodes and merchants always have `active=True`.
  - `NEW_ENTRY_ID = re.compile(r"(purpose|flow|tag|merchant)-[0-9a-f]{32}\Z")`, `MAX_NEW_ENTRIES = 200`
  - `validate_additions(additions: TaxonomyAdditions, snapshot: WorkbookSnapshot) -> tuple[ValidationIssue, ...]`. Uses the codes in spec D2. Each issue sets `label_id` to the draft ID.
  - `merged_registries(snapshot, additions) -> tuple[tuple[TaxonomyNode, ...], tuple[Merchant, ...]]`
  - `write_additions(workbook, additions: TaxonomyAdditions) -> None`. Appends to `Taxonomy`/`TaxonomyTable` and `Merchants`/`MerchantsTable` with the Global Constraints headers. Writes `Parent ID` `None` for roots.
  - `additions_round_trip_issues(additions, post: WorkbookSnapshot) -> list[ValidationIssue]` (code `taxonomy_round_trip_failed`).

- [ ] **Step 1: Write failing tests.** Use a fixture helper `_with_taxonomy(tmp_path)`: `create_supported_workbook`, then append `food` (root purpose) and `groceries` (child of `food`), plus a labelled transaction on `groceries`. Use `append_table_rows` and `openpyxl`.

```python
def nid(dim): return f"{dim}-{uuid.uuid4().hex}"

def test_valid_purpose_path_and_flow_pass(tmp_path):
    snap = read_snapshot(_with_taxonomy(tmp_path)); a, b = nid("purpose"), nid("purpose")
    adds = TaxonomyAdditions(nodes=(TaxonomyNode(a, "purpose", "Transport", None, True),
                                    TaxonomyNode(b, "purpose", "Matatu", a, True),
                                    TaxonomyNode(nid("flow"), "flow", "Expense", None, True)))
    assert validate_additions(adds, snap) == ()

@pytest.mark.parametrize("name", ["", "   ", "=HYPERLINK(\"x\")", "+254700", "-5", "@cmd", "a\tb", "x" * 121])
def test_invalid_names_rejected(tmp_path, name): ... # code == "invalid_name"

def test_duplicate_name_case_and_space_insensitive(tmp_path): ...   # " groceries " under food -> "duplicate_name"
def test_duplicate_between_two_drafts(tmp_path): ...                # two "Fuel" roots -> "duplicate_name"
def test_parent_with_labels_rejected(tmp_path): ...                 # child under groceries -> "parent_has_labels"
def test_unknown_parent_and_flat_dimensions(tmp_path): ...          # "unknown_parent"; flow with parent -> "hierarchy_not_allowed"
def test_bad_id_prefix_and_existing_id(tmp_path): ...               # "flow-…" on a purpose -> "invalid_new_id"; id "food" -> "invalid_new_id"
def test_more_than_200_rejected(tmp_path): ...                      # "too_many_new_entries"
def test_write_additions_round_trips(tmp_path): ...                 # write to a copy, read_snapshot, nodes and merchant present, no snapshot error issues
```

- [ ] **Step 2: Run them and confirm they fail**

Run: `.venv/bin/python -m pytest tests/test_taxonomy_additions.py -q`
Expected: FAIL, the module is missing.

- [ ] **Step 3: Implement `taxonomy_additions.py`**

Compare names with `display_name.strip().casefold()`. A Purpose draft's parent may be another draft in the same request. Validate parents in dependency order and reject cycles among drafts with `unknown_parent`.

- [ ] **Step 4: Run the tests and confirm they pass**

Run: `.venv/bin/python -m pytest tests/test_taxonomy_additions.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add finance_workflow/taxonomy_additions.py tests/test_taxonomy_additions.py
git commit -m "feat(taxonomy): validate and write owner-created drafts"
```

### Task 3: Import decisions carry drafts

**Files:**
- Modify: `finance_workflow/models.py` (`ChangePreview`)
- Modify: `finance_workflow/operations.py` (`resolve_import_decisions`, `_validate_apply_request`, `_prepare_import_metadata`, `_write_temporary_workbook`, the `verify` closure)
- Modify: `finance_workflow/api/schemas.py`, `finance_workflow/api/services.py` (`resolve`, `preview_response`), `finance_workflow/api/openapi.json`, `finance_workflow/api/__init__.py`
- Test: `tests/test_import_suggestions.py` (domain), `tests/test_api/test_import_review.py` (API)

**Interfaces:**
- Consumes: Task 2's `TaxonomyAdditions`, `validate_additions`, `merged_registries`, `write_additions`, `additions_round_trip_issues`.
- Produces:
  - `ChangePreview.taxonomy_additions: TaxonomyAdditions = TaxonomyAdditions()`
  - `resolve_import_decisions(preview, decisions, additions: TaxonomyAdditions | None = None) -> ChangePreview`. `None` keeps the preview's existing additions. A value replaces them.
  - API model `NewEntry(ApiModel)`: `id: constr(regex=NEW_ENTRY_ID pattern)`, `dimension: Literal["purpose","flow","tag","merchant"]`, `display_name: constr(min_length=1, max_length=120)`, `parent_id: Optional[constr(max_length=128)] = Field(...)`
  - `DecisionRequest.new_entries: List[NewEntry] = Field(default_factory=list, max_items=200)`. It is optional in the contract, so existing clients keep working.
  - `ImportPreview.new_entries: List[NewEntry]` (required in the response)
  - Helper `additions_from_entries(entries: list[NewEntry]) -> TaxonomyAdditions` in `services.py`, used by Tasks 3 and 6.

- [ ] **Step 1: Write the failing domain test.** `test_import_apply_writes_drafts_and_labels_atomically`: build a preview as in `tests/test_api/test_import_review.py::_preview`, then resolve it with a draft Purpose `Transport` and one draft merchant, with the row approved on both. `apply_preview` succeeds, and `read_snapshot` shows the node, the merchant, the label and the alias.
- [ ] **Step 2: Write the failing guard test.** `test_import_apply_rejects_invalid_draft_without_writing`: the draft name is `=1+1`. Apply fails with `invalid_name` and the workbook fingerprint is unchanged.
- [ ] **Step 3: Write the failing API test.** `test_decisions_accept_new_entries_and_echo_them`: a PUT with `new_entries` and a decision using the draft ID returns 200, `can_apply` is true, and `new_entries` is echoed. A PUT that uses a draft ID without sending its entry returns 422 `invalid_decision`.
- [ ] **Step 4: Run them and confirm they fail**

Run: `.venv/bin/python -m pytest tests/test_import_suggestions.py tests/test_api/test_import_review.py -q`
Expected: the three new tests FAIL.

- [ ] **Step 5: Implement.** Validate assignments in `resolve` and `_prepare_import_metadata` against `merged_registries(snapshot, preview.taxonomy_additions)`. In `_validate_apply_request`, add the `validate_additions` issues to the blocking set. In `services.resolve`, a non-empty `validate_additions` result raises 422 `invalid_new_entry`, whose message is fixed: "A new Purpose, Flow, Tag or Merchant is invalid or duplicates an existing one." Add `NewEntry`, the two fields and the `0.3.0` version to `openapi.json`.
- [ ] **Step 6: Run the tests and the contract test**

Run: `.venv/bin/python -m pytest tests/test_import_suggestions.py tests/test_api -q`
Expected: PASS, including `test_contract.py`.

- [ ] **Step 7: Regenerate the client types**

Run: `cd web && npm run generate:api-types && npm run typecheck`
Expected: exit 0.

- [ ] **Step 8: Commit**

```bash
git add finance_workflow tests web/src/api/types.ts
git commit -m "feat(import): create Purpose, Flow, Tag and Merchant during review"
```

### Task 4: Ledger label changes domain

**Files:**
- Create: `finance_workflow/label_changes.py`
- Modify: `finance_workflow/operations.py` (`_prepare_import_metadata` calls the shared alias helper)
- Test: `tests/test_label_changes.py`

**Interfaces:**
- Consumes: Tasks 1 and 2.
- Produces:
  - `@dataclass(frozen=True) class LabelChange: transaction_id: str; purpose_leaf_id: str; flow_id: str | None; tag_ids: tuple[str, ...]; merchant_id: str | None`
  - `@dataclass(frozen=True) class LabelChangeSet: source_fingerprint: str; taxonomy_fingerprint: str; additions: TaxonomyAdditions; changes: tuple[LabelChange, ...]`
  - `MAX_LABEL_CHANGES = 5000`
  - `check_label_changes(workbook_path: Path, change_set: LabelChangeSet) -> tuple[ValidationIssue, ...]`. Writes nothing. Codes:
    - `stale_change`: fingerprint mismatch
    - every Task 2 code
    - `unknown_transaction`: no real Transaction ID in the workbook
    - `duplicate_change`: the same transaction twice
    - `too_many_changes`
    - the `validate_import_assignment` codes, against the merged registries
    - `merchant_alias_conflict`
    - `no_changes`
  - `apply_label_changes(workbook_path: Path, change_set: LabelChangeSet, *, confirmed: bool) -> ApplyResult`. Returns `confirmation_required` when not confirmed. Runs the check, then `guarded_workbook_write`. Its `write` calls `write_additions`, then rewrites `TransactionLabelsTable` (helper `_replace_label_rows(workbook, replace_ids: set[str], new_rows) -> None`), then appends aliases. Its `verify` requires the new label set to match exactly for the changed IDs, and requires `additions_round_trip_issues`.
  - `resolve_merchant_alias(normalized_description: str, merchant_id: str, existing: Sequence[MerchantAlias], proposed: dict[str, MerchantAlias], seed: str) -> tuple[MerchantAlias | None, bool, ValidationIssue | None]`. It returns (the alias to expect, whether to write it, the issue). This is the alias logic now inline in `_prepare_import_metadata`, lifted out unchanged. The alias ID stays `alias_{uuid5(NAMESPACE_URL, f"{seed}|{merchant_id}|{normalized}").hex}` with `seed` = transaction ID.

`_replace_label_rows` reads every body row of the table, drops rows whose Transaction ID is in `replace_ids`, and appends `new_rows`. It writes the body back from the first body row, clears any leftover rows below, and sets `table.ref` to the new last row. It keeps at least one body row in the ref, as the template does.

- [ ] **Step 1: Write failing tests**

```python
def test_relabel_replaces_purpose_flow_and_tags(tmp_path): ...
    # row has purpose A, flow F, tags T1,T2; change to purpose B, flow None, tags (T1,)
    # after apply: exactly {purpose B, tag T1} for that id, all owner-approved/manual; other rows untouched; snapshot has no error issues
def test_label_changes_with_new_purpose_and_merchant(tmp_path): ... # draft purpose + draft merchant; alias written once for 2 rows sharing a description
def test_stale_fingerprint_writes_nothing(tmp_path): ...            # "stale_change", fingerprint unchanged
def test_unknown_and_duplicate_transactions(tmp_path): ...          # "unknown_transaction", "duplicate_change"
def test_merchant_alias_conflict(tmp_path): ...                     # existing alias -> merchant M1, change sets M2 -> "merchant_alias_conflict"
def test_purpose_required(tmp_path): ...                            # purpose "" -> "purpose_required"
def test_check_mode_writes_nothing(tmp_path): ...                   # check returns () for a valid set; fingerprint unchanged
def test_apply_requires_confirmation(tmp_path): ...
```

- [ ] **Step 2: Run them and confirm they fail**

Run: `.venv/bin/python -m pytest tests/test_label_changes.py -q`
Expected: FAIL, the module is missing.

- [ ] **Step 3: Implement `label_changes.py` and switch `_prepare_import_metadata` to `resolve_merchant_alias`**

- [ ] **Step 4: Run the new tests and the import regressions**

Run: `.venv/bin/python -m pytest tests/test_label_changes.py tests/test_workbook_operations.py tests/test_import_suggestions.py tests/test_api -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add finance_workflow/label_changes.py finance_workflow/operations.py tests/test_label_changes.py
git commit -m "feat(ledger): relabel existing transactions through the guarded writer"
```

### Task 5: Description groups with suggestions

**Files:**
- Create: `finance_workflow/label_groups.py`
- Modify: `finance_workflow/operations.py` (export `row_suggestion = _row_suggestion`, plus `fit_review_model(snapshot) -> ModelBundle | None` lifted out of `preview_import` lines 165–170)
- Test: `tests/test_label_groups.py`

**Interfaces:**
- Consumes: `recommend_classification`, `ClassifierPolicy()`, `row_suggestion`, `fit_review_model`.
- Produces:
  - `@dataclass(frozen=True) class LabelGroup` with these fields:
    - `group_key: str`: first 16 hex characters of the sha256 of the normalized description
    - `sample_description: str`
    - `transaction_ids: tuple[str, ...]`
    - `count: int`
    - `income_minor: int`, `expense_minor: int`
    - `first_date_iso: str`, `last_date_iso: str`
    - `status: Literal["unlabeled", "partial", "labeled"]`
    - `purpose_leaf_id`, `flow_id`, `merchant_id`: `str | None`. Each is set only when every row agrees and its label is owner-approved.
    - `tag_ids: tuple[str, ...]`
    - `mixed: bool`
    - `suggestion: ClassificationSuggestion | None`
    - `abstention_reason: str | None`
  - `build_label_groups(snapshot: WorkbookSnapshot, *, include_suggestions: bool = True) -> tuple[tuple[LabelGroup, ...], int]`. The int is the count of rows without a Transaction ID; they are not grouped. Sort order: `unlabeled`, then `partial`, then `labeled`. Within a status, count descending, then `sample_description` case-folded.
  - The status counts owner-approved Purpose labels only: every row has one means `labeled`, some do means `partial`, none do means `unlabeled`. The suggestion is computed once per group, from the sample description, and only for groups that are not `labeled`.

- [ ] **Step 1: Write failing tests.** Use synthetic rows with `"NAIVAS SUPERMARKET 123"` ×3, `"Naivas  Supermarket-123"` ×1 (same group after normalization) and `"KPLC TOKEN"` ×2, one of them labelled.

```python
def test_groups_by_normalized_description(): ...   # 2 groups; naivas count 4
def test_status_and_uniform_values(): ...          # kplc "partial"; labeled group exposes purpose_leaf_id only when uniform+approved; mixed=True on disagreement
def test_rows_without_id_counted_not_grouped(): ...
def test_alias_rule_suggestion(): ...              # active exact alias for naivas -> suggestion.merchant_id set, assignment_method "approved_rule"
def test_no_model_gives_abstention(): ...          # no approved labels -> suggestion None, abstention_reason non-empty
def test_sort_order(): ...
```

- [ ] **Step 2: Run them and confirm they fail**

Run: `.venv/bin/python -m pytest tests/test_label_groups.py -q`
Expected: FAIL.

- [ ] **Step 3: Implement `label_groups.py`.** Normalize with the existing `operations._normalized_alias_pattern`. Do not copy it. Money goes through `sqlite_store.to_minor_units`.
- [ ] **Step 4: Run the tests and the import regressions**

Run: `.venv/bin/python -m pytest tests/test_label_groups.py tests/test_import_suggestions.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add finance_workflow/label_groups.py finance_workflow/operations.py tests/test_label_groups.py
git commit -m "feat(ledger): group identical descriptions with pending suggestions"
```

### Task 6: Ledger API endpoints

**Files:**
- Modify: `finance_workflow/api/schemas.py`, `services.py`, `app.py`, `openapi.json`
- Test: `tests/test_api/test_ledger_changes.py`

**Interfaces:**
- Consumes: Tasks 3–5.
- Produces:
  - `GET /api/v1/ledger/groups`. Query: `status: Literal["needs_review","all"] = "needs_review"` (`needs_review` = `unlabeled` + `partial`), `q: str | None` (max 120, case-folded substring of `sample_description`), `page` (1–10000), `page_size` (1–100, default 25). Response: `LabelGroupPage{items: List[LabelGroupOut], page, page_size, total, unidentified_count, source_fingerprint, taxonomy_fingerprint}`. `LabelGroupOut` mirrors `LabelGroup` and reuses the existing `Suggestion` model. `transaction_ids` is capped at 5000. operationId `listLabelGroups`.
  - `POST /api/v1/ledger/changes`. Request `LedgerChangeRequest{mode: Literal["check","apply"], source_fingerprint, taxonomy_fingerprint, new_entries: List[NewEntry] (max 200), label_changes: List[LabelChangeIn] (max 5000)}`. `LabelChangeIn` = `{transaction_id, purpose_leaf_id, flow_id, tag_ids, merchant_id}`, with the constraints of `AssignmentDecision`. Response `LedgerChangeResponse{applied: bool, can_apply: bool, affected_transaction_count: int, new_entry_count: int, issues: List[LedgerIssue], cache_status: Literal["current","rebuild_required","not_applicable"]}`. `LedgerIssue{code, severity, message, transaction_id: Optional, entry_id: Optional}`. operationId `submitLedgerChanges`.
  - Status codes:
    - `check` always returns 200 with its issues.
    - `apply` returns 409 `stale_change` when the fingerprints are stale.
    - `apply` returns 409 `change_rejected` for any other blocking issue.
    - `apply` returns 200 with `applied: true` on success, then refreshes the cache with the import apply's success and failure handling. Lift that handling into `FinanceApiService._refresh_after_write() -> tuple[str, bool]` and use it in both places.
  - `_LEDGER_MESSAGES: dict[str, str]` maps each code to a fixed sentence. Unknown codes fall back to "This change needs correction before apply."

- [ ] **Step 1: Write failing tests.** Use `TestClient` with `headers={"origin": "http://testserver"}` on mutations, the same way `test_import_review.py` does.

```python
def test_groups_lists_needs_review_first_with_fingerprints(tmp_path): ...
def test_check_then_apply_labels_group_and_refreshes_cache(tmp_path): ...  # applied True, cache_status "current", GET /transactions shows purpose_path
def test_apply_stale_returns_409_and_writes_nothing(tmp_path): ...        # modify workbook between check and apply
def test_apply_with_invalid_draft_returns_409_change_rejected(tmp_path): ...
def test_check_reports_issue_codes_without_private_text(tmp_path): ...    # description text absent from response body
def test_mutation_without_origin_is_403(tmp_path): ...
```

- [ ] **Step 2: Run them and confirm they fail**

Run: `.venv/bin/python -m pytest tests/test_api/test_ledger_changes.py -q`
Expected: FAIL with 404s.

- [ ] **Step 3: Implement the routes, add both paths and the six schemas to `openapi.json`, and regenerate the types**

Run: `cd web && npm run generate:api-types`

- [ ] **Step 4: Run the API suite and the type check**

Run: `.venv/bin/python -m pytest tests/test_api -q && (cd web && npm run typecheck)`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add finance_workflow/api tests/test_api/test_ledger_changes.py web/src/api/types.ts
git commit -m "feat(api): ledger groups and check/apply label changes"
```

### Task 7: Combobox component and draft store

**Files:**
- Create: `web/src/components/combobox.ts`, `web/src/state/taxonomy_drafts.ts`
- Modify: `web/src/api/client.ts` (add `labelGroups(query)`, `ledgerChanges(body)`), `web/src/styles.css` (minimal combobox, listbox and chip rules using the existing custom properties)
- Test: `web/tests/combobox.test.ts`, `web/tests/taxonomy_drafts.test.ts`

**Interfaces:**
- Consumes: the generated types `NewEntry`, `TaxonomyResponse`, `LabelGroupPage`, `LedgerChangeRequest`, `LedgerChangeResponse`.
- Produces:
  - `interface ComboOption { id: string; text: string }`
  - `createCombobox(opts: { id: string; label: string; help: string; options: () => ComboOption[]; allowCreate: boolean; createLabel?: (text: string) => string; onCreate?: (text: string) => string | null; onChange?: (id: string | null) => void; required?: boolean }) => { element: HTMLElement; value(): string | null; setValue(id: string | null): void; focus(): void }`. `onCreate` returns the new option ID, or `null` to refuse.
  - `createMultiCombobox(...same, but value(): string[]; setValue(ids: string[]))`, which shows chips. Each chip's remove button is labelled `Remove <text>`.
  - ARIA: `input[role=combobox][aria-expanded][aria-controls][aria-autocomplete=list][aria-activedescendant]` and `ul[role=listbox] > li[role=option][aria-selected]`. Keys: ArrowDown/ArrowUp move, Enter picks, Escape closes and restores the last committed text, Tab commits nothing. A blur with text that matches no option keeps the old value.
  - `createDraftStore() => { entries(): NewEntry[]; add(dimension, displayName, parentId: string | null): NewEntry; remove(id): void; clear(): void; withDrafts(t: Taxonomy): Taxonomy; resolvePurposePath(text: string, t: Taxonomy): string | null; subscribe(fn): () => void }`
    - `resolvePurposePath` splits on `>` or `›` and trims each part. It reuses existing or draft nodes, matching the case-folded name under the same parent, and adds drafts for the missing levels. It returns the leaf ID, or `null` if any part is empty.
    - IDs are `${dimension}-${crypto.randomUUID().replaceAll("-", "")}`.

- [ ] **Step 1: Write failing tests**

```ts
it("filters case-insensitively and offers Create only without an exact match", ...)   // "groc" -> Groceries + Create "groc"; " groceries " -> no Create
it("supports keyboard pick and Escape restore", ...)
it("calls onCreate and selects the returned id", ...)
it("multi: adds chips and removes by button", ...)
it("resolvePurposePath reuses existing levels and drafts missing ones", ...)          // "Food > Snacks" with Food existing -> 1 draft, parent food
it("resolvePurposePath treats / as part of a name and rejects empty parts", ...)      // "Airtime/Data" one node; "Food >  > X" -> null
it("withDrafts adds draft nodes to purpose_tree and choices", ...)
it("draft ids match the server pattern", ...)                                          // /^(purpose|flow|tag|merchant)-[0-9a-f]{32}$/
```

- [ ] **Step 2: Run them and confirm they fail**

Run: `cd web && npx vitest run tests/combobox.test.ts tests/taxonomy_drafts.test.ts`
Expected: FAIL, the modules are missing.

- [ ] **Step 3: Implement the component, the store and the client methods**

- [ ] **Step 4: Run the tests and the type check**

Run: `cd web && npx vitest run tests/combobox.test.ts tests/taxonomy_drafts.test.ts && npm run typecheck`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add web/src/components/combobox.ts web/src/state/taxonomy_drafts.ts web/src/api/client.ts web/src/styles.css web/tests/combobox.test.ts web/tests/taxonomy_drafts.test.ts
git commit -m "feat(web): accessible type-to-create combobox and draft store"
```

### Task 8: Classification form on comboboxes; import review sends drafts

**Files:**
- Modify: `web/src/features/review/classification_form.ts`, `web/src/features/import/import_page.ts`, `web/src/features/import/import_state.ts`, `web/src/features/import/import_table.ts` (pass the store through)
- Test: `web/tests/classification_form.test.ts` (update), `web/tests/import_state.test.ts` (extend), `web/e2e/review-controls.spec.ts` (update the selectors)

**Interfaces:**
- Consumes: Task 7.
- Produces: `createClassificationForm(taxonomy: () => Taxonomy, initial, onChange?, options: { compactHelp?: boolean; drafts?: DraftStore } = {})`. The only signature change is that `taxonomy` is now a getter, so drafts appear without rebuilding the form. `element`, `values()`, `setValues()` and `ClassificationForm` are unchanged. Without `drafts`, `allowCreate` is false.
  - Import state gains `drafts: DraftStore`. The `saveDecisions` body adds `new_entries: drafts.entries()`. On load, drafts are seeded from `preview.new_entries`.

The `HELP` copy for Purpose becomes: "Required. Why the money moved, such as Groceries or Rent. Type to search. To add a new one, type its name; use > for a sub-category, for example Food > Groceries." Merchant help adds: "Type a new name to add it."

- [ ] **Step 1: Update the form tests to drive comboboxes.** Assert that a Purpose created in form A appears in form B when both share one store, and that `values()` returns the draft ID.
- [ ] **Step 2: Add an import-state test.** `saveDecisions` includes `new_entries` equal to the store entries. A 409 `stale_preview` keeps both the choices and the drafts.
- [ ] **Step 3: Run them and confirm they fail**

Run: `cd web && npx vitest run tests/classification_form.test.ts tests/import_state.test.ts`
Expected: FAIL.

- [ ] **Step 4: Implement**

- [ ] **Step 5: Run the unit and e2e tests**

Run: `cd web && npm run test:unit && npm run test:e2e`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add web/src web/tests web/e2e
git commit -m "feat(web): type or create classification values during import review"
```

### Task 9: Organize page

**Files:**
- Create: `web/src/features/organize/organize_page.ts`, `web/src/features/organize/organize_state.ts`
- Modify: `web/src/main.ts` (register `lazyPage("organize", "Organize", createOrganizePage)` between Ledger and Import), `web/src/features/ledger/ledger_page.ts` (note text)
- Create: `web/tests/organize_state.test.ts`, `web/e2e/organize.spec.ts`
- Modify: `web/e2e/fixtures/write_workbook.py` (add an `organize` fixture: a supported workbook with 3 description groups, IDs on every row, one Purpose tree `Food > Groceries`, no labels)

**Interfaces:**
- Consumes: Tasks 6–8.
- Produces:
  - `organize_state.ts`: `interface GroupChoice { values: ClassificationValues; selected: boolean }`, `createOrganizeState(page: LabelGroupPage)`, and `buildLedgerChange(state, drafts, mode): LedgerChangeRequest`. That function expands each selected group into one `label_changes` item per `transaction_id`, with the group's values. `isReady(state): boolean` is true when at least one group is selected and every selected group has a Purpose.
  - Page layout and behaviour:
    - Filter (`needs_review` or `all`), search, and a table: description, rows, spend, current values or "Mixed", suggestion, and a checkbox per group.
    - One shared classification form applies to the selected groups. The "Use suggestion" button on a row fills the form from that row's suggestion and does not approve it.
    - **Check** calls `mode:"check"` and shows "N rows in M groups will be labelled; K new entries will be created", or the issues.
    - **Apply** is enabled only after a clean check, and is disabled again whenever the selection, the values or the drafts change. It calls `mode:"apply"`. On success it clears the drafts and the selection and reloads the groups.
    - A 409 `stale_change` keeps everything on screen and shows "The workbook changed. Reload the groups, then check again."
    - Loading, empty ("Every group is labelled") and error states use the existing `load-state` status pattern.
  - Ledger note: "This view is read-only. To set Purpose, Flow, Merchant or Tags, use Organize. To edit dates, descriptions or amounts, use the R dashboard."

- [ ] **Step 1: Write failing state tests.** Cover: the expansion is per transaction; `isReady` requires a Purpose; any change after a check invalidates it; the request carries the page's fingerprints.
- [ ] **Step 2: Write the failing e2e test** (`organize` fixture):
  1. Search a group and select it.
  2. Type `Food > Snacks` and Create.
  3. Check: the summary shows 1 new entry.
  4. Apply. The group leaves `needs_review`, and the Ledger shows `Food › Snacks` on its rows.
  5. Second case: change the workbook on disk between check and apply (the harness rewrites the file). The stale message appears and the selections remain.
- [ ] **Step 3: Run them and confirm they fail**

Run: `cd web && npx vitest run tests/organize_state.test.ts && npx playwright test e2e/organize.spec.ts`
Expected: FAIL.

- [ ] **Step 4: Implement**

- [ ] **Step 5: Run the full verification**

Run: `cd web && npm run build && npm run test:unit && npm run test:e2e && cd .. && .venv/bin/python -m pytest -q`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add web finance_workflow tests
git commit -m "feat(web): Organize page to label ledger groups"
```

### Task 10: Docs and integration gate

**Files:**
- Modify: `docs/quickstart.md` (add a "Classify transactions" section: create while importing, label history in Organize, what Check and Apply do, and that Excel can still edit the Taxonomy), `docs/cheatsheet.md` (the two new endpoints), `README.md` (one line on Organize)

- [ ] **Step 1: Write the docs.** No real descriptions or amounts in examples.
- [ ] **Step 2: Run the full gate**

Run: `.venv/bin/python -m pytest -q && cd web && npm run check:api-types && npm run build && npm run test:unit && npm run test:e2e`
Expected: all pass, and `check:api-types` shows no diff.

- [ ] **Step 3: Run the R suite to confirm the dashboard still reads the workbook**

Run: `Rscript -e 'testthat::test_dir("R/tests")'`
Expected: no failures.

- [ ] **Step 4: Commit**

```bash
git add docs README.md
git commit -m "docs: classify transactions in the web app"
```

## Stop conditions

- A guarded-write regression in Task 1 (any baseline test changes outcome): stop and report. Do not adjust the tests to fit.
- `_replace_label_rows` cannot keep `TransactionLabelsTable` valid in Excel (the round-trip or `test_excel_preservation.py` fails): stop. Do not switch to deleting rows with `delete_rows`.
- Any need to write the workbook from TypeScript, or to persist drafts in browser storage: stop and ask.
