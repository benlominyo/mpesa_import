import type { components } from "../src/api/types";

type Row = components["schemas"]["ImportRow"];
type Suggestion = components["schemas"]["Suggestion"];
export type Preview = components["schemas"]["ImportPreview"];

export function suggestion(patch: Partial<Suggestion> = {}): Suggestion {
  return {
    purpose_leaf_id: "groceries", flow_id: null, tag_ids: [], merchant_id: "merchant_a",
    assignment_method: "approved_rule", confidence: null, rationale: "Alias match", support_by_facet: {},
    evaluation_by_facet: {}, pending: true, ...patch,
  };
}

export function row(id: string, patch: Partial<Row> = {}): Row {
  return {
    transaction_id: id, date_iso: "2026-01-05", description: `Synthetic ${id}`, income_minor: null,
    expense_minor: 1000, destination_sheet: "January", suggestion: null, abstention_reason: "No evidence",
    decision: null, duplicate_candidate: false, duplicate_evidence: [], duplicate_decision: null, left_out: false, ...patch,
  };
}

export function preview(rows: Row[], patch: Partial<Preview> = {}): Preview {
  return {
    preview_id: "p1", expires_at: "2026-12-22T12:00:00Z", rows, issues: [], source_fingerprint: "sf",
    taxonomy_fingerprint: "tf", can_apply: false, blockers: [], new_entries: [], ...patch,
  };
}
