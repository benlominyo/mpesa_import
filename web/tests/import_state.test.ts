import { describe, expect, test, vi } from "vitest";
import { ApiProblem } from "../src/api/client";
import {
  applyAllowed, createImportState, draftsChanged, importOnlyApproved, includeAll, markStale, onApplyResult, pruneDrafts, purposesInUse, runApply, selectRows, setDuplicate, setLeftOut, setRow, stageDecisions,
} from "../src/features/import/import_state";
import { preview, row } from "./import_fixtures";

const values = { purposeLeafId: "rent", flowId: null, tagIds: [], merchantId: null, duplicate: null };
const applied = { workbook_applied: true, cache_status: "current" as const, included_count: 1, skipped_count: 0, left_out_count: 0, refresh_required: false };
const status = { ready: true, fingerprint: "f2", taxonomy_fingerprint: "tf", transaction_count: 4, cache_status: "current" as const };

function stagedState() {
  return { ...setRow(createImportState(preview([row("a")])), "a", values, true), phase: "staged" as const, canApply: true };
}

function fakeClient(apply: () => Promise<typeof applied>) {
  return {
    apply: vi.fn(apply),
    status: vi.fn(async () => status),
    saveDecisions: vi.fn(async () => preview([row("a")], { can_apply: true })),
  };
}

describe("import state", () => {
  test("stale or expired preview disables Apply", () => {
    expect(applyAllowed(stagedState())).toBe(true);
    expect(applyAllowed(markStale(stagedState()))).toBe(false);
    expect(applyAllowed(onApplyResult(stagedState(), new ApiProblem(404, "preview_not_found", "gone")))).toBe(false);
    expect(onApplyResult(stagedState(), new ApiProblem(404, "preview_not_found", "gone")).phase).toBe("expired");
    expect(applyAllowed({ ...stagedState(), canApply: false })).toBe(false);
    expect(applyAllowed({ ...stagedState(), phase: "editing" })).toBe(false);
  });

  test("an edit after staging needs staging again", () => {
    const edited = setRow(stagedState(), "a", { ...values, purposeLeafId: "groceries" }, true);
    expect(edited.phase).toBe("editing");
    expect(applyAllowed(edited)).toBe(false);
  });

  test("stale result keeps the reviewer's choices", () => {
    const stale = onApplyResult(stagedState(), new ApiProblem(409, "stale_preview", "changed"));
    expect(stale.phase).toBe("stale");
    expect(stale.rows.get("a")).toEqual({ values, approved: true, leftOut: false });
  });

  test("lost apply response refreshes status and never re-posts", async () => {
    const client = fakeClient(async () => { throw new TypeError("Failed to fetch"); });
    const result = await runApply(stagedState(), client);
    expect(result.phase).toBe("unknown_result");
    expect(client.apply).toHaveBeenCalledTimes(1);
    expect(client.status).toHaveBeenCalledTimes(1);
    expect(applyAllowed(result)).toBe(false);
    expect(result.message).toMatch(/may have been applied/i);
  });

  test("409 preview_consumed shows already-applied guidance", async () => {
    const client = fakeClient(async () => { throw new ApiProblem(409, "preview_consumed", "x"); });
    const result = await runApply(stagedState(), client);
    expect(result.phase).toBe("unknown_result");
    expect(result.message).toMatch(/already/i);
    expect(client.apply).toHaveBeenCalledTimes(1);
    expect(client.status).toHaveBeenCalledTimes(1);
  });

  test("a 5xx from apply is an unknown result, never recoverable", async () => {
    const client = fakeClient(async () => { throw new ApiProblem(500, "internal_error", "The request could not be completed."); });
    const result = await runApply(stagedState(), client);
    expect(result.phase).toBe("unknown_result");
    expect(result.message).toMatch(/may have been applied/i);
    expect(client.apply).toHaveBeenCalledTimes(1);
    expect(client.status).toHaveBeenCalledTimes(1);
  });

  test("an unreadable 2xx apply body is an unknown result", async () => {
    const client = fakeClient(async () => null as unknown as typeof applied);
    const result = await runApply(stagedState(), client);
    expect(result.phase).toBe("unknown_result");
  });

  test("the status read after apply is handed to the caller", async () => {
    const seen: unknown[] = [];
    await runApply(stagedState(), fakeClient(async () => { throw new TypeError("Failed to fetch"); }), (s) => seen.push(s));
    await runApply(stagedState(), fakeClient(async () => applied), (s) => seen.push(s));
    expect(seen).toEqual([status, status]);
  });

  test("a 409 business refusal stays recoverable", async () => {
    const result = await runApply(stagedState(), fakeClient(async () => { throw new ApiProblem(409, "preview_incomplete", "Resolve rows."); }));
    expect(result.phase).toBe("staged");
    expect(result.message).toBe("Resolve rows.");
  });

  test("a successful apply reports the counts and locks the preview", async () => {
    const result = await runApply(stagedState(), fakeClient(async () => applied));
    expect(result.phase).toBe("applied");
    expect(result.message).toMatch(/1 row/);
    expect(applyAllowed(result)).toBe(false);
  });

  test("apply is not sent when not allowed", async () => {
    const client = fakeClient(async () => applied);
    await runApply({ ...stagedState(), phase: "editing" }, client);
    expect(client.apply).not.toHaveBeenCalled();
  });

  test("staging stores the server's can_apply and keeps local choices", async () => {
    const client = fakeClient(async () => applied);
    const state = setRow(createImportState(preview([row("a")])), "a", values, true);
    const staged = await stageDecisions(state, client);
    expect(client.saveDecisions).toHaveBeenCalledWith("p1", expect.objectContaining({ source_fingerprint: "sf", taxonomy_fingerprint: "tf" }));
    expect(staged.phase).toBe("staged");
    expect(staged.canApply).toBe(true);
    expect(staged.rows.get("a")).toEqual({ values, approved: true, leftOut: false });
  });

  test("staging a stale preview marks it stale", async () => {
    const client = { ...fakeClient(async () => applied), saveDecisions: vi.fn(async () => { throw new ApiProblem(409, "stale_preview", "x"); }) };
    const staged = await stageDecisions(setRow(createImportState(preview([row("a")])), "a", values, true), client);
    expect(staged.phase).toBe("stale");
  });
});

describe("import drafts", () => {
  const entry = { id: `flow-${"b".repeat(32)}`, dimension: "flow" as const, display_name: "Gift out", parent_id: null };

  test("seeds drafts from the preview echo without duplicating", () => {
    const state = createImportState(preview([row("a")], { new_entries: [entry] }));
    expect(state.drafts.entries()).toEqual([entry]);
  });

  test("saveDecisions sends only drafts used by a row that will be written", async () => {
    let state = createImportState(preview([row("a"), row("b"), row("c")]));
    const [used, , unapproved, leftOut] = ["used", "unused", "unapproved", "left out"].map((n) => state.drafts.add("flow", n, null));
    state = setRow(state, "a", { ...values, flowId: used!.id }, true);
    state = setRow(state, "b", { ...values, flowId: unapproved!.id }, false);
    state = setLeftOut(setRow(state, "c", { ...values, flowId: leftOut!.id }, true), ["c"], true);
    const client = fakeClient(async () => applied);
    await stageDecisions(state, client);
    const body = (client.saveDecisions.mock.calls[0] as unknown[])[1] as { new_entries: unknown[] };
    expect(body.new_entries).toEqual([used]);
  });

  test("saveDecisions sends the drafts, and stale keeps choices and drafts", async () => {
    const base = createImportState(preview([row("a")]));
    const tag = base.drafts.add("tag", "Safari", null);
    const chosen = { ...values, tagIds: [tag.id] };
    const state = setRow(base, "a", chosen, true);
    const client = fakeClient(async () => applied);
    await stageDecisions(state, client);
    expect(client.saveDecisions).toHaveBeenCalledWith("p1", expect.objectContaining({ new_entries: [tag] }));
    const stale = await stageDecisions(state, { ...client, saveDecisions: vi.fn(async () => { throw new ApiProblem(409, "stale_preview", "x"); }) });
    expect(stale.phase).toBe("stale");
    expect(stale.rows.get("a")!.values).toEqual(chosen);
    expect(stale.drafts.entries()).toHaveLength(1);
  });

  test("an invalid_new_entry error shows the server message", async () => {
    const state = setRow(createImportState(preview([row("a")])), "a", values, true);
    const out = await stageDecisions(state, { saveDecisions: vi.fn(async () => { throw new ApiProblem(422, "invalid_new_entry", "That name is not allowed."); }) });
    expect(out.message).toBe("That name is not allowed.");
  });

  test("removing a chosen draft clears the choice and it is never sent", async () => {
    const base = createImportState(preview([row("a")]));
    const draft = base.drafts.add("flow", "Gift out", null);
    const state = setRow(base, "a", { ...values, flowId: draft.id }, true);
    base.drafts.remove(draft.id);
    const pruned = pruneDrafts(state);
    expect(pruned.rows.get("a")!.values.flowId).toBeNull();
    expect(pruneDrafts(pruned)).toBe(pruned);
    const client = fakeClient(async () => applied);
    await stageDecisions(pruned, client);
    const body = (client.saveDecisions.mock.calls[0] as unknown[])[1] as { decisions: { flow_id: string | null }[]; new_entries: unknown[] };
    expect(body.decisions[0]!.flow_id).toBeNull();
    expect(body.new_entries).toEqual([]);
  });
});

describe("drafts changed after staging", () => {
  async function staged() {
    const base = setRow(createImportState(preview([row("a")])), "a", values, true);
    const unused = base.drafts.add("tag", "Safari", null);
    const client = fakeClient(async () => applied);
    const state = await stageDecisions(base, client);
    expect(applyAllowed(state)).toBe(true);
    return { state, unused, client };
  }

  test("removing an unused draft requires a new save, and the next save omits it", async () => {
    const { state, unused, client } = await staged();
    state.drafts.remove(unused.id);
    const next = draftsChanged(pruneDrafts(state));
    expect(next.phase).toBe("editing");
    expect(applyAllowed(next)).toBe(false);
    await stageDecisions(next, client);
    const body = (client.saveDecisions.mock.calls[1] as unknown[])[1] as { new_entries: unknown[] };
    expect(body.new_entries).toEqual([]);
  });

  test("adding a draft after staging requires a new save", async () => {
    const { state } = await staged();
    state.drafts.add("flow", "Gift out", null);
    expect(applyAllowed(draftsChanged(state))).toBe(false);
  });

  test("leaves an editing or locked state alone", () => {
    const editing = createImportState(preview([row("a")]));
    expect(draftsChanged(editing)).toBe(editing);
    const applying = { ...editing, phase: "applying" as const };
    expect(draftsChanged(applying)).toBe(applying);
  });
});

describe("purposesInUse", () => {
  const withRows = (a: string | null, b: string | null) => {
    let s = createImportState(preview([row("a"), row("b")]));
    s = setRow(s, "a", { ...values, purposeLeafId: a }, false);
    return setRow(s, "b", { ...values, purposeLeafId: b }, false);
  };

  test("a form's own Purpose is exempt unless another row or the batch form holds it", () => {
    expect(purposesInUse(withRows("food", null), [null], "food").has("food")).toBe(false);
    expect(purposesInUse(withRows("food", "food"), [null], "food").has("food")).toBe(true);
    expect(purposesInUse(withRows("food", null), ["food"], "food").has("food")).toBe(true);
    // The batch form asking: a row holds the same Purpose.
    expect(purposesInUse(withRows(null, "food"), ["food"], "food").has("food")).toBe(true);
    expect(purposesInUse(withRows(null, null), ["food"], "food").has("food")).toBe(false);
    expect(purposesInUse(withRows("food", "rent"), [null]).has("food")).toBe(true);
  });

});

describe("leaving rows out", () => {
  const dup = (id: string, evidence: string[]) => row(id, { duplicate_candidate: true, duplicate_evidence: evidence });

  test("only ledger evidence starts as Skip", () => {
    const state = createImportState(preview([dup("r", ["receipt"]), dup("t", ["transaction id"]), dup("d", ["date", "expense"])]));
    expect(state.rows.get("r")!.values.duplicate).toBe("skip");
    expect(state.rows.get("t")!.values.duplicate).toBe("skip");
    expect(state.rows.get("d")!.values.duplicate).toBeNull();
  });

  test("importOnlyApproved includes approved rows and leaves out the rest", () => {
    let state = createImportState(preview([row("a"), row("b"), row("c"), dup("s", ["date"])]));
    state = setLeftOut(setRow(state, "a", values, true), ["a"], true); // approved, but left out earlier
    state = setDuplicate(state, "s", "skip");
    state = importOnlyApproved(selectRows(state, ["b"], true)); // selection is ignored
    expect(["a", "b", "c", "s"].map((id) => state.rows.get(id)!.leftOut)).toEqual([false, true, true, false]);
    expect(state.rows.get("s")!.values.duplicate).toBe("skip");
    expect(state.phase).toBe("editing");
  });

  test("importOnlyApproved with nothing approved throws", () => {
    expect(() => importOnlyApproved(createImportState(preview([row("a")])))).toThrow("Approve at least one row first.");
  });

  test("includeAll clears every leftOut", () => {
    const state = includeAll(setLeftOut(createImportState(preview([row("a"), row("b")])), ["a", "b"], true));
    expect([...state.rows.values()].map((r) => r.leftOut)).toEqual([false, false]);
  });

  test("createImportState reads left_out from the preview", () => {
    expect(createImportState(preview([row("a", { left_out: true })])).rows.get("a")!.leftOut).toBe(true);
  });

  test("onApplyResult message names left-out rows", () => {
    const done = onApplyResult(stagedState(), { ...applied, included_count: 2, skipped_count: 1, left_out_count: 3 });
    expect(done.message).toBe("Applied 2 rows to the workbook, skipped 1 and left out 3 for later.");
    expect(done.leftOutAfterApply).toBe(3);
    expect(onApplyResult(stagedState(), applied).message).toBe("Applied 1 row to the workbook and skipped 0.");
  });
});

