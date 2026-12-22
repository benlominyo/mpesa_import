import { describe, expect, it } from "vitest";
import type { components } from "../src/api/types";
import {
  buildFieldEditRequest,
  canApply,
  createEditState,
  editError,
  markChecked,
  setValues,
} from "../src/features/ledger/ledger_edit_state";

type Row = components["schemas"]["TransactionRow"];
type Status = components["schemas"]["WorkbookStatus"];

const row: Row = {
  transaction_id: "tx-1", period: "2026-01", date_iso: "2026-01-06", description: "Synthetic shop",
  income_minor: null, expense_minor: 12550, purpose_path: null, flow: null, merchant: null, tag_names: [],
  review_status: "pending", assignment_method: null, exception_reason: "",
};
const status: Status = { ready: true, fingerprint: "fp", taxonomy_fingerprint: "tfp", transaction_count: 1, cache_status: "current" };
const okResponse = { applied: false, can_apply: true, affected_transaction_count: 1, new_entry_count: 0, issues: [], cache_status: "not_applicable" as const };

describe("ledger edit state", () => {
  it("prefills the row's values as display text", () => {
    const state = createEditState(row, status);
    expect(state.values).toEqual({ dateIso: "2026-01-06", description: "Synthetic shop", income: "", expense: "125.50" });
  });

  it("builds one field edit with minor units and the status fingerprints", () => {
    const state = setValues(createEditState(row, status), { dateIso: "2026-01-07", description: "Synthetic market", income: "", expense: "1,000.05" });
    expect(buildFieldEditRequest(state, "check")).toEqual({
      mode: "check", source_fingerprint: "fp", taxonomy_fingerprint: "tfp", new_entries: [], label_changes: [],
      field_edits: [{ transaction_id: "tx-1", date_iso: "2026-01-07", description: "Synthetic market", income_minor: null, expense_minor: 100005 }],
    });
  });

  it("reports an invalid amount and blocks the request", () => {
    const state = setValues(createEditState(row, status), { ...createEditState(row, status).values, expense: "12.345" });
    expect(editError(state)).toBe("Amounts must be numbers like 1,250.00, with at most two decimals.");
    expect(() => buildFieldEditRequest(state, "check")).toThrow();
  });

  it("requires a date and a description", () => {
    const base = createEditState(row, status).values;
    expect(editError(setValues(createEditState(row, status), { ...base, dateIso: "" }))).toBe("Enter a date.");
    expect(editError(setValues(createEditState(row, status), { ...base, description: "  " }))).toBe("Enter a description.");
  });

  it("enables apply only for the exact values that passed check", () => {
    let state = setValues(createEditState(row, status), { ...createEditState(row, status).values, description: "Synthetic market" });
    expect(canApply(state)).toBe(false);
    state = markChecked(state, okResponse);
    expect(canApply(state)).toBe(true);
    state = setValues(state, { ...state.values, description: "Synthetic market 2" });
    expect(canApply(state)).toBe(false);
  });

  it("a check with issues does not enable apply", () => {
    const state = markChecked(createEditState(row, status), { ...okResponse, can_apply: false });
    expect(canApply(state)).toBe(false);
  });
});
