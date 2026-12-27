import { ApiProblem } from "../../api/client";
import type { components } from "../../api/types";
import type { DraftStore } from "../../state/taxonomy_drafts";
import type { ClassificationValues } from "../review/review_state";

type Schemas = components["schemas"];
type Group = Schemas["LabelGroupOut"];
type LedgerChangeRequest = Schemas["LedgerChangeRequest"];

/** The effective choice for one group: the shared form's values, and whether it is selected. */
export interface GroupChoice {
  values: ClassificationValues;
  selected: boolean;
}

interface Selected {
  transactionIds: string[];
  status: Group["status"];
}

export interface OrganizeState {
  /** The last loaded page; its fingerprints travel with every change. */
  page: Schemas["LabelGroupPage"];
  /** By group_key, so a selection survives paging and reloads. */
  selected: Map<string, Selected>;
  /** The one shared form's values. */
  values: ClassificationValues;
  /** Set only by a clean check; any later change clears it. */
  checkedSignature: string | null;
}

/** The server's per-request limit on label changes. */
export const MAX_ROWS_PER_CHANGE = 5000;

const EMPTY: ClassificationValues = { purposeLeafId: null, flowId: null, tagIds: [], merchantId: null, duplicate: null };

export function createOrganizeState(page: Schemas["LabelGroupPage"]): OrganizeState {
  return { page, selected: new Map(), values: EMPTY, checkedSignature: null };
}

/** A newly loaded page. Selected groups shown on it take its current IDs; the rest stay as they were. */
export function withPage(state: OrganizeState, page: Schemas["LabelGroupPage"]): OrganizeState {
  const selected = new Map(state.selected);
  for (const g of page.items) {
    if (selected.has(g.group_key)) selected.set(g.group_key, { transactionIds: [...g.transaction_ids], status: g.status });
  }
  const sameSource = page.source_fingerprint === state.page.source_fingerprint
    && page.taxonomy_fingerprint === state.page.taxonomy_fingerprint;
  return { ...state, page, selected, checkedSignature: sameSource ? state.checkedSignature : null };
}

export function selectGroup(state: OrganizeState, group: Group, on: boolean): OrganizeState {
  if (on && !group.bulk_labelable) return state;
  const selected = new Map(state.selected);
  if (on) selected.set(group.group_key, { transactionIds: [...group.transaction_ids], status: group.status });
  else selected.delete(group.group_key);
  return { ...state, selected, checkedSignature: null };
}

export function clearSelection(state: OrganizeState): OrganizeState {
  return { ...state, selected: new Map(), checkedSignature: null };
}

export function setValues(state: OrganizeState, values: ClassificationValues): OrganizeState {
  return { ...state, values: { ...values, tagIds: [...values.tagIds] }, checkedSignature: null };
}

/** Drafts changed: an earlier check no longer covers the request. */
export function invalidateCheck(state: OrganizeState): OrganizeState {
  return { ...state, checkedSignature: null };
}

export function choiceFor(state: OrganizeState, groupKey: string): GroupChoice {
  return { values: state.values, selected: state.selected.has(groupKey) };
}

export function selectionSummary(state: OrganizeState) {
  let rows = 0;
  for (const s of state.selected.values()) rows += s.transactionIds.length;
  return { groups: state.selected.size, rows };
}

/** Applying replaces existing labels, so say so when a selected group already has some. */
export function needsReplaceNote(state: OrganizeState): boolean {
  return [...state.selected.values()].some((s) => s.status !== "unlabeled");
}

export function isReady(state: OrganizeState): boolean {
  return state.selected.size > 0 && state.values.purposeLeafId !== null && selectionSummary(state).rows <= MAX_ROWS_PER_CHANGE;
}

/** Why Check is off when the selection is over the server's per-request limit; null otherwise. */
export function selectionLimitMessage(state: OrganizeState): string | null {
  const { rows } = selectionSummary(state);
  if (rows <= MAX_ROWS_PER_CHANGE) return null;
  if ([...state.selected.values()].some((s) => s.transactionIds.length > MAX_ROWS_PER_CHANGE)) {
    return "This group has more than 5,000 rows, which is more than one change can hold. Label it in Excel for now.";
  }
  return `Select at most ${MAX_ROWS_PER_CHANGE.toLocaleString("en-US")} rows per change (selected: ${rows.toLocaleString("en-US")}).`;
}

/** The requested page, kept between 1 and the last page for `total` items. */
export function clampPage(page: number, total: number, pageSize: number): number {
  return Math.min(Math.max(1, page), Math.max(1, Math.ceil(total / pageSize)));
}

export function buildLedgerChange(
  state: OrganizeState, drafts: Pick<DraftStore, "usedBy">, mode: LedgerChangeRequest["mode"],
): LedgerChangeRequest {
  const purpose = state.values.purposeLeafId;
  if (!isReady(state) || purpose === null) throw new RangeError("Select a group and choose a Purpose first.");
  const { flowId, tagIds, merchantId } = state.values;
  const label_changes = [...state.selected.values()].flatMap((s) => s.transactionIds.map((transaction_id) => ({
    transaction_id, purpose_leaf_id: purpose, flow_id: flowId, tag_ids: [...tagIds], merchant_id: merchantId,
  })));
  return {
    mode,
    source_fingerprint: state.page.source_fingerprint,
    taxonomy_fingerprint: state.page.taxonomy_fingerprint,
    new_entries: drafts.usedBy([purpose, flowId, merchantId, ...tagIds]),
    label_changes,
  };
}

const signature = (state: OrganizeState, drafts: Pick<DraftStore, "usedBy">) =>
  JSON.stringify(buildLedgerChange(state, drafts, "check"));

/** Records a check. Only a check the server says can apply enables Apply. */
export function markChecked(
  state: OrganizeState, drafts: Pick<DraftStore, "usedBy">, result: Schemas["LedgerChangeResponse"],
): OrganizeState {
  return { ...state, checkedSignature: result.can_apply && isReady(state) ? signature(state, drafts) : null };
}

/** Apply is valid only for the exact request the last clean check ran on. */
export function canApply(state: OrganizeState, drafts: Pick<DraftStore, "usedBy">): boolean {
  return state.checkedSignature !== null && isReady(state) && state.checkedSignature === signature(state, drafts);
}

/** What to tell the owner when Apply fails (stale_change is shown by the page). A fresh check is always required. */
export function applyErrorMessage(error: unknown): string {
  if (error instanceof ApiProblem && (error.code === "workbook_locked" || error.code === "unsupported_feature")) return error.message;
  if (error instanceof ApiProblem && error.code === "change_rejected") return `${error.message} Check again before applying.`;
  return "The changes could not be applied. Check again before applying.";
}

/** The apply succeeded even when the follow-up reload fails, so keep the success and add the next step. */
export function reloadFailedMessage(done: string): string {
  return `${done} The labels were saved, but the groups could not be reloaded. Use Reload groups.`;
}
