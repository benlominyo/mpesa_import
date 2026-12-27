import { describe, expect, test } from "vitest";
import { ApiProblem } from "../src/api/client";
import type { components } from "../src/api/types";
import { createDraftStore, type NewEntry } from "../src/state/taxonomy_drafts";
import {
  applyErrorMessage, buildLedgerChange, canApply, clampPage, reloadFailedMessage, choiceFor, createOrganizeState, isReady, markChecked, needsReplaceNote, selectGroup,
  selectionLimitMessage, selectionSummary, setValues, withPage,
} from "../src/features/organize/organize_state";

type Group = components["schemas"]["LabelGroupOut"];
type Page = components["schemas"]["LabelGroupPage"];

function group(key: string, ids: string[], status: Group["status"] = "unlabeled"): Group {
  return {
    group_key: key, sample_description: `Synthetic ${key}`, transaction_ids: ids, count: ids.length,
    income_minor: 0, expense_minor: 100, first_date_iso: "2026-01-01", last_date_iso: "2026-01-02",
    status, purpose_leaf_id: null, flow_id: null, merchant_id: null, tag_ids: [], mixed: false,
    suggestion: null, abstention_reason: null, bulk_labelable: true,
  };
}

function page(items: Group[], fingerprints = { source: "src-1", taxonomy: "tax-1" }): Page {
  return {
    items, page: 1, page_size: 25, total: items.length, unidentified_count: 0,
    source_fingerprint: fingerprints.source, taxonomy_fingerprint: fingerprints.taxonomy,
  };
}

const draft = { id: "purpose-0123456789abcdef0123456789abcdef", dimension: "purpose" as const, display_name: "Snacks", parent_id: null };
const values = { purposeLeafId: draft.id, flowId: "flow-x", tagIds: ["tag-a"], merchantId: null, duplicate: null };
const typo = { id: "flow-0123456789abcdef0123456789abcdef", dimension: "flow" as const, display_name: "tar", parent_id: null };
const drafts = (entries: NewEntry[] = [draft]) => {
  const store = createDraftStore();
  store.replace(entries);
  return store;
};
const clean = { applied: false, can_apply: true, affected_transaction_count: 3, new_entry_count: 1, issues: [], cache_status: "not_applicable" as const };

function readyState() {
  let s = createOrganizeState(page([group("g1", ["t1", "t2"]), group("g2", ["t3"]), group("g3", ["t4"])]));
  s = selectGroup(s, s.page.items[0]!, true);
  s = selectGroup(s, s.page.items[1]!, true);
  return setValues(s, values);
}

describe("organize state", () => {
  test("expands each selected group into one change per transaction", () => {
    const body = buildLedgerChange(readyState(), drafts(), "check");
    expect(body.mode).toBe("check");
    expect(body.label_changes.map((c) => c.transaction_id)).toEqual(["t1", "t2", "t3"]);
    for (const change of body.label_changes) {
      expect(change).toEqual({ transaction_id: change.transaction_id, purpose_leaf_id: draft.id, flow_id: "flow-x", tag_ids: ["tag-a"], merchant_id: null });
    }
    expect(body.new_entries).toEqual([draft]);
    expect(selectionSummary(readyState())).toEqual({ groups: 2, rows: 3 });
  });

  test("a new entry that no value uses is not sent", () => {
    expect(buildLedgerChange(readyState(), drafts([draft, typo]), "apply").new_entries).toEqual([draft]);
  });

  test("the request carries the page's fingerprints", () => {
    const s = withPage(readyState(), page([group("g1", ["t1", "t2"])], { source: "src-2", taxonomy: "tax-2" }));
    const body = buildLedgerChange(s, drafts(), "apply");
    expect(body).toMatchObject({ mode: "apply", source_fingerprint: "src-2", taxonomy_fingerprint: "tax-2" });
  });

  test("isReady needs a selected group and a Purpose", () => {
    expect(isReady(readyState())).toBe(true);
    expect(isReady(setValues(readyState(), { ...values, purposeLeafId: null }))).toBe(false);
    const none = createOrganizeState(page([group("g1", ["t1"])]));
    expect(isReady(setValues(none, values))).toBe(false);
    expect(() => buildLedgerChange(setValues(readyState(), { ...values, purposeLeafId: null }), drafts(), "check")).toThrow();
  });

  test("a clean check allows apply only for the exact selection, values and drafts", () => {
    const checked = markChecked(readyState(), drafts(), clean);
    expect(canApply(checked, drafts())).toBe(true);
    expect(canApply(markChecked(readyState(), drafts(), { ...clean, can_apply: false }), drafts())).toBe(false);
    // Selection change.
    expect(canApply(selectGroup(checked, checked.page.items[2]!, true), drafts())).toBe(false);
    expect(selectGroup(checked, checked.page.items[0]!, false).checkedSignature).toBeNull();
    // Values change, even back to the same values.
    expect(canApply(setValues(checked, { ...values, flowId: null }), drafts())).toBe(false);
    expect(setValues(checked, values).checkedSignature).toBeNull();
    // Drafts change.
    expect(canApply(checked, drafts([]))).toBe(false);
    // New fingerprints from a reload.
    expect(canApply(withPage(checked, page(checked.page.items, { source: "src-9", taxonomy: "tax-1" })), drafts())).toBe(false);
  });

  test("selection survives page changes by group key and follows reloaded IDs", () => {
    const s = readyState();
    const other = withPage(s, { ...page([group("g9", ["t9"])]), page: 2 });
    expect(selectionSummary(other)).toEqual({ groups: 2, rows: 3 });
    expect(choiceFor(other, "g1")).toEqual({ values, selected: true });
    expect(choiceFor(other, "g9").selected).toBe(false);
    const reloaded = withPage(other, page([group("g1", ["t1", "t2", "t5"], "partial")]));
    expect(buildLedgerChange(reloaded, drafts(), "check").label_changes.map((c) => c.transaction_id)).toEqual(["t1", "t2", "t5", "t3"]);
    expect(needsReplaceNote(s)).toBe(false);
    expect(needsReplaceNote(reloaded)).toBe(true);
  });
});

describe("organize messages", () => {
  test("a locked or macro-enabled workbook shows the server's message", () => {
    expect(applyErrorMessage(new ApiProblem(409, "workbook_locked", "Close the workbook in Excel, then check again.")))
      .toBe("Close the workbook in Excel, then check again.");
    expect(applyErrorMessage(new ApiProblem(409, "unsupported_feature", "Macro-enabled workbooks (.xlsm) are not supported.")))
      .toBe("Macro-enabled workbooks (.xlsm) are not supported.");
    expect(applyErrorMessage(new ApiProblem(409, "change_rejected", "Not applied."))).toBe("Not applied. Check again before applying.");
    expect(applyErrorMessage(new TypeError("x"))).toBe("The changes could not be applied. Check again before applying.");
  });

  test("a failed reload after apply keeps the success and adds what to do", () => {
    expect(reloadFailedMessage("Labelled 3 rows.")).toBe(
      "Labelled 3 rows. The labels were saved, but the groups could not be reloaded. Use Reload groups.");
  });
});

describe("organize limits", () => {
  test("clampPage keeps the page between 1 and the last page", () => {
    expect(clampPage(3, 30, 25)).toBe(2);
    expect(clampPage(2, 30, 25)).toBe(2);
    expect(clampPage(0, 30, 25)).toBe(1);
    expect(clampPage(5, 0, 25)).toBe(1);
    expect(clampPage(4, 100, 25)).toBe(4);
  });

  test("more than 5,000 selected rows blocks Check and says why", () => {
    const ids = (prefix: string, n: number) => Array.from({ length: n }, (_, i) => `${prefix}${i}`);
    let s = createOrganizeState(page([group("big", ids("a", 4000)), group("more", ids("b", 1001))]));
    s = setValues(selectGroup(s, s.page.items[0]!, true), values);
    expect(isReady(s)).toBe(true);
    expect(selectionLimitMessage(s)).toBeNull();
    s = selectGroup(s, s.page.items[1]!, true);
    expect(isReady(s)).toBe(false);
    expect(selectionLimitMessage(s)).toBe("Select at most 5,000 rows per change (selected: 5,001).");
    expect(() => buildLedgerChange(s, drafts(), "check")).toThrow(RangeError);
  });

  test("one group over 5,000 rows gets its own message", () => {
    const ids = Array.from({ length: 5001 }, (_, i) => `t${i}`);
    let s = createOrganizeState(page([group("huge", ids), group("small", ["x"])]));
    s = selectGroup(s, s.page.items[0]!, true);
    const huge = "This group has more than 5,000 rows, which is more than one change can hold. Label it in Excel for now.";
    expect(selectionLimitMessage(s)).toBe(huge);
    expect(selectionLimitMessage(selectGroup(s, s.page.items[1]!, true))).toBe(huge);
  });

  test("a group that is not bulk-labelable cannot be selected", () => {
    const s = createOrganizeState(page([{ ...group("none", ["t1"]), bulk_labelable: false }]));
    expect(selectGroup(s, s.page.items[0]!, true).selected.size).toBe(0);
  });
});
