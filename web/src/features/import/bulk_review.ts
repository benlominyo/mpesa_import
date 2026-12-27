import type { components } from "../../api/types";
import { buildImportDecision, type AssignmentDecision, type ClassificationValues } from "../review/review_state";
import type { ImportReviewState } from "./import_state";

type Row = components["schemas"]["ImportRow"];
type Suggestion = components["schemas"]["Suggestion"];

export type RowFilter = "all" | "unresolved" | "suggested" | "abstained" | "duplicate" | "conflict" | "ledger";

/** Evidence that proves the row is already in the ledger; a fuzzy date match does not. */
const IN_LEDGER = ["receipt", "transaction id"];

export function isInLedger(row: Row): boolean {
  return row.duplicate_candidate && row.duplicate_evidence.some((e) => IN_LEDGER.includes(e));
}

export function suggestionValues(s: Suggestion): ClassificationValues {
  return { purposeLeafId: s.purpose_leaf_id, flowId: s.flow_id, tagIds: [...s.tag_ids], merchantId: s.merchant_id, duplicate: null };
}

function sameClassification(a: ClassificationValues, b: ClassificationValues): boolean {
  return a.purposeLeafId === b.purposeLeafId && a.flowId === b.flowId && a.merchantId === b.merchantId
    && [...a.tagIds].sort().join("\u0000") === [...b.tagIds].sort().join("\u0000");
}

function isSkipped(state: ImportReviewState, id: string): boolean {
  return state.rows.get(id)?.values.duplicate === "skip";
}

/** Needs a decision: an unset duplicate choice, or an included row without an approved Purpose. */
export function isUnresolved(state: ImportReviewState, row: Row): boolean {
  const choice = state.rows.get(row.transaction_id);
  if (!choice) return true;
  if (choice.leftOut) return false;
  if (row.duplicate_candidate && choice.values.duplicate === null) return true;
  return choice.values.duplicate !== "skip" && !choice.approved;
}

/** The owner chose values that differ from the row's suggestion. */
export function isConflict(state: ImportReviewState, row: Row): boolean {
  const choice = state.rows.get(row.transaction_id);
  if (!row.suggestion || !choice || choice.values.purposeLeafId === null) return false;
  return !sameClassification(choice.values, suggestionValues(row.suggestion));
}

/** The row's month as YYYY-MM. */
const monthOf = (row: Row) => row.date_iso.slice(0, 7);

/**
 * Ledger rows have their own filter. One the owner sets to Import needs a decision, so it shows in the others too.
 * A null month means all months.
 */
export function filterRows(state: ImportReviewState, filter: RowFilter, month: string | null = null): Row[] {
  const rows = state.preview.rows.filter((r) => (month === null || monthOf(r) === month)
    && (filter === "ledger" ? isInLedger(r) : !(isInLedger(r) && isSkipped(state, r.transaction_id))));
  switch (filter) {
    case "all": case "ledger": return rows;
    case "unresolved": return rows.filter((r) => isUnresolved(state, r));
    case "suggested": return rows.filter((r) => r.suggestion !== null);
    case "abstained": return rows.filter((r) => r.suggestion === null);
    case "duplicate": return rows.filter((r) => r.duplicate_candidate);
    case "conflict": return rows.filter((r) => isConflict(state, r));
  }
}

/** Every month in the statement, oldest first, with its unfinished rows. A row left out for later is unfinished. */
export function monthCounts(state: ImportReviewState): { month: string; left: number }[] {
  const counts = new Map<string, number>();
  for (const row of state.preview.rows) {
    const left = state.rows.get(row.transaction_id)?.leftOut ? !isInLedger(row) : isUnresolved(state, row);
    counts.set(monthOf(row), (counts.get(monthOf(row)) ?? 0) + (left ? 1 : 0));
  }
  return [...counts].sort(([a], [b]) => a.localeCompare(b)).map(([month, left]) => ({ month, left }));
}

export interface SuggestionGroup {
  key: string;
  values: ClassificationValues;
  method: Suggestion["assignment_method"];
  ids: string[];
}

/**
 * Undecided rows grouped only when every suggested facet, Merchant included, is identical.
 * Approved, left-out and skipped rows are never grouped, so accepting a group cannot overwrite them.
 * A null month means all months.
 */
export function groupBySuggestion(state: ImportReviewState, month: string | null = null): SuggestionGroup[] {
  const groups = new Map<string, SuggestionGroup>();
  for (const row of state.preview.rows) {
    if (month !== null && monthOf(row) !== month) continue;
    const choice = state.rows.get(row.transaction_id);
    if (!row.suggestion || !choice || choice.approved || choice.leftOut || choice.values.duplicate === "skip") continue;
    const values = suggestionValues(row.suggestion);
    const key = JSON.stringify([values.purposeLeafId, values.flowId, values.merchantId, [...values.tagIds].sort(), row.suggestion.assignment_method]);
    const group = groups.get(key) ?? { key, values, method: row.suggestion.assignment_method, ids: [] };
    group.ids.push(row.transaction_id);
    groups.set(key, group);
  }
  return [...groups.values()];
}

/** Selected rows a batch will change; approved rows are locked and only counted. */
export function batchSummary(state: ImportReviewState, values: ClassificationValues) {
  const selected = state.preview.rows.map((r) => r.transaction_id).filter((id) => state.selected.has(id));
  const ids = selected.filter((id) => !state.rows.get(id)?.approved);
  return { count: ids.length, ids, values, lockedCount: selected.length - ids.length };
}

/** One decision per preview row, every key present; duplicate choice only on candidates. */
export function decisionsFor(state: ImportReviewState): AssignmentDecision[] {
  return state.preview.rows.map((row) => {
    const choice = state.rows.get(row.transaction_id)!;
    const values = { ...choice.values, duplicate: row.duplicate_candidate ? choice.values.duplicate : null };
    return buildImportDecision(row.transaction_id, values, choice.approved, choice.leftOut);
  });
}

export function reviewCounts(state: ImportReviewState) {
  const counts = { included: 0, skipped: 0, leftOut: 0, unresolved: 0, rule: 0, model: 0, manual: 0 };
  for (const row of state.preview.rows) {
    if (state.rows.get(row.transaction_id)!.leftOut) {
      counts.leftOut += 1;
      continue;
    }
    if (isSkipped(state, row.transaction_id)) counts.skipped += 1;
    else counts.included += 1;
    if (isUnresolved(state, row)) counts.unresolved += 1;
    const choice = state.rows.get(row.transaction_id)!;
    if (!choice.approved) continue;
    if (row.suggestion && sameClassification(choice.values, suggestionValues(row.suggestion))) {
      counts[row.suggestion.assignment_method === "approved_rule" ? "rule" : "model"] += 1;
    } else counts.manual += 1;
  }
  return counts;
}
