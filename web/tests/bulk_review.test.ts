import { describe, expect, test } from "vitest";
import { batchSummary, decisionsFor, filterRows, groupBySuggestion, monthCounts, reviewCounts } from "../src/features/import/bulk_review";
import { applyBatch, createImportState, selectRows, setDuplicate, setLeftOut, setRow } from "../src/features/import/import_state";
import { preview, row, suggestion } from "./import_fixtures";

const values = { purposeLeafId: "rent", flowId: null, tagIds: [], merchantId: null, duplicate: null };
const inLedger = { duplicate_candidate: true, duplicate_evidence: ["receipt"] };
const ids = (rows: { transaction_id: string }[]) => rows.map((r) => r.transaction_id);

describe("bulk review", () => {
  test("bulk decision only updates selected rows", () => {
    let state = createImportState(preview([row("a"), row("b"), row("c")]));
    state = selectRows(state, ["a", "c"], true);
    const summary = batchSummary(state, values);
    expect(summary).toEqual({ count: 2, ids: ["a", "c"], values, lockedCount: 0 });
    state = applyBatch(state, values);
    expect(state.rows.get("a")).toEqual({ values, approved: true, leftOut: false });
    expect(state.rows.get("c")).toEqual({ values, approved: true, leftOut: false });
    expect(state.rows.get("b")!.approved).toBe(false);
    expect(state.rows.get("b")!.values.purposeLeafId).toBeNull();
  });

  test("a batch without a Purpose is refused", () => {
    let state = selectRows(createImportState(preview([row("a")])), ["a"], true);
    expect(() => applyBatch(state, { ...values, purposeLeafId: null })).toThrow(/Purpose/);
  });

  test("a batch never approves a skipped duplicate", () => {
    let state = createImportState(preview([row("a", { duplicate_candidate: true }), row("b")]));
    state = setDuplicate(state, "a", "skip");
    state = applyBatch(selectRows(state, ["a", "b"], true), values);
    expect(state.rows.get("a")!.approved).toBe(false);
    expect(state.rows.get("a")!.values.duplicate).toBe("skip");
    expect(state.rows.get("b")!.approved).toBe(true);
  });

  test("suggestion never pre-fills an approved decision", () => {
    const state = createImportState(preview([row("a", { suggestion: suggestion(), abstention_reason: null })]));
    expect(state.rows.get("a")).toEqual({
      values: { purposeLeafId: null, flowId: null, tagIds: [], merchantId: null, duplicate: null },
      approved: false, leftOut: false,
    });
    expect(decisionsFor(state)[0]).toMatchObject({ owner_approved: false, purpose_leaf_id: null });
  });

  test("an owner decision already staged on the server is kept", () => {
    const decision = {
      transaction_id: "a", purpose_leaf_id: "rent", flow_id: null, tag_ids: ["t"], merchant_id: null,
      owner_approved: true, duplicate_decision: null, left_out: false,
    };
    const state = createImportState(preview([row("a", { decision })]));
    expect(state.rows.get("a")).toEqual({ values: { ...values, tagIds: ["t"] }, approved: true, leftOut: false });
  });

  test("rows with different suggested merchants are not grouped for one batch", () => {
    const rows = [
      row("a", { suggestion: suggestion({ merchant_id: "m1" }) }),
      row("b", { suggestion: suggestion({ merchant_id: "m2" }) }),
      row("c", { suggestion: suggestion({ merchant_id: "m1" }) }),
      row("d"),
    ];
    const groups = groupBySuggestion(createImportState(preview(rows)));
    expect(groups.map((g) => g.ids)).toEqual([["a", "c"], ["b"]]);
    expect(groups[0]!.values).toMatchObject({ merchantId: "m1", purposeLeafId: "groceries" });
  });

  test("a batch skips approved rows", () => {
    let state = selectRows(setRow(createImportState(preview([row("a"), row("b")])), "a", values, true), ["a", "b"], true);
    const groceries = { ...values, purposeLeafId: "groceries" };
    expect(batchSummary(state, groceries)).toMatchObject({ count: 1, ids: ["b"], lockedCount: 1 });
    state = applyBatch(state, groceries);
    expect(state.rows.get("a")!.values.purposeLeafId).toBe("rent");
    expect(state.rows.get("b")!.values.purposeLeafId).toBe("groceries");
  });

  test("groups exclude approved, left-out and skipped rows", () => {
    const same = { suggestion: suggestion() };
    let state = createImportState(preview([
      row("a", same), row("b", same), row("c", { ...same, duplicate_candidate: true, duplicate_evidence: ["date"] }), row("d", same),
    ]));
    state = setLeftOut(setDuplicate(setRow(state, "a", values, true), "c", "skip"), ["b"], true);
    expect(groupBySuggestion(state).flatMap((g) => g.ids)).toEqual(["d"]);
  });

  test("groups follow the chosen month", () => {
    const same = { suggestion: suggestion() };
    const state = createImportState(preview([row("a", same), row("b", { ...same, date_iso: "2026-03-05" })]));
    expect(groupBySuggestion(state, "2026-03").map((g) => g.ids)).toEqual([["b"]]);
    expect(groupBySuggestion(state).map((g) => g.ids)).toEqual([["a", "b"]]);
  });

  test("duplicate choices are independent per row", () => {
    let state = createImportState(preview([
      row("a", { duplicate_candidate: true }), row("b", { duplicate_candidate: true }),
    ]));
    state = setDuplicate(state, "a", "skip");
    state = setDuplicate(state, "b", "import");
    expect(state.rows.get("a")!.values.duplicate).toBe("skip");
    expect(state.rows.get("b")!.values.duplicate).toBe("import");
    expect(() => setDuplicate(createImportState(preview([row("x")])), "x", "skip")).toThrow();
  });

  test("decisions send all eight keys, duplicate choice only for candidates", () => {
    let state = createImportState(preview([row("a", { duplicate_candidate: true }), row("b")]));
    state = setDuplicate(state, "a", "import");
    state = setRow(state, "b", values, true);
    const decisions = decisionsFor(state);
    for (const d of decisions) expect(Object.keys(d)).toHaveLength(8);
    expect(decisions[0]!.duplicate_decision).toBe("import");
    expect(decisions[1]).toMatchObject({ duplicate_decision: null, owner_approved: true, purpose_leaf_id: "rent" });
  });

  test("approval is dropped when the Purpose is cleared", () => {
    const state = setRow(createImportState(preview([row("a")])), "a", { ...values, purposeLeafId: null }, true);
    expect(state.rows.get("a")!.approved).toBe(false);
  });

  test("filters and counts", () => {
    const rows = [
      row("unresolved"),
      row("suggested", { suggestion: suggestion({ assignment_method: "model", confidence: 0.6 }), abstention_reason: null }),
      row("dup", { duplicate_candidate: true }),
      row("conflict", { suggestion: suggestion(), abstention_reason: null }),
    ];
    let state = createImportState(preview(rows));
    state = setRow(state, "suggested", { ...values, purposeLeafId: "groceries", merchantId: "merchant_a" }, true);
    state = setRow(state, "conflict", values, true);
    state = setDuplicate(state, "dup", "skip");
    expect(filterRows(state, "unresolved").map((r) => r.transaction_id)).toEqual(["unresolved"]);
    expect(filterRows(state, "suggested").map((r) => r.transaction_id)).toEqual(["suggested", "conflict"]);
    expect(filterRows(state, "abstained").map((r) => r.transaction_id)).toEqual(["unresolved", "dup"]);
    expect(filterRows(state, "duplicate").map((r) => r.transaction_id)).toEqual(["dup"]);
    expect(filterRows(state, "conflict").map((r) => r.transaction_id)).toEqual(["conflict"]);
    expect(reviewCounts(state)).toEqual({ included: 3, skipped: 1, leftOut: 0, unresolved: 1, rule: 0, model: 1, manual: 1 });
  });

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

  test("a left-out row is not unresolved and is counted as left out", () => {
    let state = createImportState(preview([row("a"), row("b")]));
    state = setLeftOut(setRow(state, "a", values, true), ["b"], true);
    expect(reviewCounts(state)).toMatchObject({ included: 1, leftOut: 1, unresolved: 0 });
  });

  test("decisionsFor never sends an approved left-out row", () => {
    let state = setLeftOut(setRow(createImportState(preview([row("a")])), "a", values, true), ["a"], true);
    expect(decisionsFor(state)[0]).toMatchObject({ left_out: true, owner_approved: false, duplicate_decision: null });
    state = setLeftOut(state, ["a"], false);
    expect(decisionsFor(state)[0]).toMatchObject({ left_out: false, owner_approved: true, purpose_leaf_id: "rent" });
  });
});

