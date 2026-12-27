import { ApiProblem, type ApiClient } from "../../api/client";
import type { components } from "../../api/types";
import type { ClassificationValues, DuplicateChoice } from "../review/review_state";
import { createDraftStore, purposesHeldByOthers, type DraftStore } from "../../state/taxonomy_drafts";
import { decisionsFor, isInLedger, reviewCounts } from "./bulk_review";

type Preview = components["schemas"]["ImportPreview"];
type ApplyResponse = components["schemas"]["ApplyResponse"];

export type Phase = "editing" | "saving" | "staged" | "applying" | "applied" | "stale" | "expired" | "unknown_result";

export interface RowChoice {
  values: ClassificationValues;
  approved: boolean;
  /** Left out of this apply; it comes back on the next preview of the statement. */
  leftOut: boolean;
}

/** Review state for one preview. In memory only, and never written to browser storage. */
export interface ImportReviewState {
  previewId: string;
  sourceFingerprint: string;
  taxonomyFingerprint: string;
  preview: Preview;
  rows: Map<string, RowChoice>;
  /** Entries the owner invented this session; a save sends those its written rows use. */
  drafts: DraftStore;
  selected: Set<string>;
  phase: Phase;
  canApply: boolean;
  message: string | null;
  /** Rows the last confirmed apply left out; 0 until an apply succeeds. */
  leftOutAfterApply: number;
}

const EMPTY: ClassificationValues = { purposeLeafId: null, flowId: null, tagIds: [], merchantId: null, duplicate: null };

function startingDuplicate(row: Preview["rows"][number]): DuplicateChoice | null {
  if (row.duplicate_decision !== null) return row.duplicate_decision;
  return isInLedger(row) ? "skip" : null;
}

/** Rows start from the owner's staged decision only. A suggestion never pre-fills a choice. */
export function createImportState(preview: Preview, drafts: DraftStore = createDraftStore()): ImportReviewState {
  drafts.replace(preview.new_entries);
  const rows = new Map<string, RowChoice>();
  for (const row of preview.rows) {
    const d = row.decision;
    const duplicate = startingDuplicate(row);
    rows.set(row.transaction_id, {
      values: d
        ? { purposeLeafId: d.purpose_leaf_id, flowId: d.flow_id, tagIds: [...d.tag_ids], merchantId: d.merchant_id, duplicate }
        : { ...EMPTY, duplicate },
      approved: Boolean(d?.owner_approved && d.purpose_leaf_id) && duplicate !== "skip",
      leftOut: row.left_out,
    });
  }
  return {
    previewId: preview.preview_id,
    sourceFingerprint: preview.source_fingerprint,
    taxonomyFingerprint: preview.taxonomy_fingerprint,
    preview,
    rows,
    drafts,
    selected: new Set(),
    phase: "editing",
    canApply: preview.can_apply,
    message: null,
    leftOutAfterApply: 0,
  };
}

const LOCKED: ReadonlySet<Phase> = new Set(["saving", "applying", "applied", "stale", "expired", "unknown_result"]);

function assertEditable(state: ImportReviewState) {
  if (LOCKED.has(state.phase)) throw new Error("This preview can no longer be edited.");
}

/** Any edit means the server's staged copy is out of date until staged again. */
function edited(state: ImportReviewState, rows: Map<string, RowChoice>): ImportReviewState {
  return { ...state, rows, phase: "editing", canApply: false, message: null };
}

function choice(values: ClassificationValues, approved: boolean, leftOut = false): RowChoice {
  // Approval needs a Purpose, and a skipped duplicate is never approved.
  return { values, approved: approved && values.purposeLeafId !== null && values.duplicate !== "skip", leftOut };
}

/** Clears any chosen draft the owner has since removed, so its ID is never sent. */
export function pruneDrafts(state: ImportReviewState): ImportReviewState {
  const gone = (id: string | null) => id !== null && state.drafts.wasRemoved(id);
  let changed = false;
  const rows = new Map(state.rows);
  for (const [id, row] of state.rows) {
    const v = row.values;
    if (!gone(v.purposeLeafId) && !gone(v.flowId) && !gone(v.merchantId) && !v.tagIds.some(gone)) continue;
    changed = true;
    rows.set(id, choice({
      ...v,
      purposeLeafId: gone(v.purposeLeafId) ? null : v.purposeLeafId,
      flowId: gone(v.flowId) ? null : v.flowId,
      merchantId: gone(v.merchantId) ? null : v.merchantId,
      tagIds: v.tagIds.filter((t) => !gone(t)),
    }, row.approved, row.leftOut));
  }
  return changed ? edited(state, rows) : state;
}

/** Any draft added or removed after a save makes the server's staged entries out of date. */
export function draftsChanged(state: ImportReviewState): ImportReviewState {
  return state.phase === "staged" ? { ...state, phase: "editing", canApply: false, message: null } : state;
}

/**
 * Every Purpose chosen on the page (rows plus `extra`, the batch form), minus
 * one copy of the asking form's `own`; a new level must not be added under one of them.
 */
export function purposesInUse(state: ImportReviewState, extra: (string | null)[] = [], own: string | null = null): Set<string> {
  return purposesHeldByOthers([...[...state.rows.values()].map((r) => r.values.purposeLeafId), ...extra], own);
}

export function selectRows(state: ImportReviewState, ids: Iterable<string>, selected: boolean): ImportReviewState {
  const next = new Set(state.selected);
  for (const id of ids) {
    if (!state.rows.has(id)) continue;
    if (selected) next.add(id);
    else next.delete(id);
  }
  return { ...state, selected: next };
}

export function setRow(state: ImportReviewState, id: string, values: ClassificationValues, approved: boolean): ImportReviewState {
  assertEditable(state);
  const current = state.rows.get(id);
  if (!current) throw new Error("Unknown preview row.");
  const rows = new Map(state.rows);
  rows.set(id, choice({ ...values, duplicate: current.values.duplicate }, approved, current.leftOut));
  return edited(state, rows);
}

/** Sets Purpose, Flow, Tags and Merchant on the selected rows and approves them. Approved rows are locked and skipped. */
export function applyBatch(state: ImportReviewState, values: ClassificationValues): ImportReviewState {
  assertEditable(state);
  if (!values.purposeLeafId) throw new Error("Choose a Purpose before applying a batch.");
  const rows = new Map(state.rows);
  for (const id of state.selected) {
    const current = rows.get(id);
    if (!current || current.approved) continue;
    rows.set(id, choice({ ...values, tagIds: [...values.tagIds], duplicate: current.values.duplicate }, true, current.leftOut));
  }
  return edited(state, rows);
}

export function setDuplicate(state: ImportReviewState, id: string, duplicate: DuplicateChoice): ImportReviewState {
  assertEditable(state);
  const row = state.preview.rows.find((r) => r.transaction_id === id);
  const current = state.rows.get(id);
  if (!row?.duplicate_candidate || !current) throw new Error("Only a duplicate candidate takes Import or Skip.");
  const rows = new Map(state.rows);
  rows.set(id, choice({ ...current.values, duplicate }, current.approved, current.leftOut));
  return edited(state, rows);
}

/** Approval and values are kept, so a row included again comes back as it was. */
export function setLeftOut(state: ImportReviewState, ids: Iterable<string>, leftOut: boolean): ImportReviewState {
  assertEditable(state);
  const rows = new Map(state.rows);
  for (const id of ids) {
    const current = rows.get(id);
    if (current) rows.set(id, { ...current, leftOut });
  }
  return edited(state, rows);
}

/** Approved rows are included; every other row is left out, except skipped duplicates, which stay skipped. */
export function importOnlyApproved(state: ImportReviewState): ImportReviewState {
  assertEditable(state);
  const approved = [...state.rows].filter(([, r]) => r.approved).map(([id]) => id);
  if (approved.length === 0) throw new Error("Approve at least one row first.");
  const out = [...state.rows].filter(([, r]) => !r.approved && r.values.duplicate !== "skip").map(([id]) => id);
  return setLeftOut(setLeftOut(state, approved, false), out, true);
}

export function includeAll(state: ImportReviewState): ImportReviewState {
  return setLeftOut(state, state.rows.keys(), false);
}

export function markStale(state: ImportReviewState): ImportReviewState {
  return {
    ...state,
    phase: "stale",
    canApply: false,
    message: "The workbook or taxonomy changed after this preview. Your choices are kept on screen. Create a new preview to apply them.",
  };
}

export function applyAllowed(state: ImportReviewState): boolean {
  return state.phase === "staged" && state.canApply;
}

export type NetworkError = TypeError;

const LOST_RESULT =
  "The apply response was lost. The rows may have been applied. Check the ledger before importing this statement again. The app will not retry.";

export function onApplyResult(state: ImportReviewState, result: ApplyResponse | ApiProblem | NetworkError | null): ImportReviewState {
  // A 5xx means the server may have consumed the preview mid-write, so the
  // outcome is unknown, exactly like a lost response.
  if (result === null || (result instanceof ApiProblem && result.status >= 500)) {
    return { ...state, phase: "unknown_result", canApply: false, message: LOST_RESULT };
  }
  if (result instanceof ApiProblem) {
    switch (result.code) {
      case "stale_preview":
        return markStale(state);
      case "preview_not_found":
        return { ...state, phase: "expired", canApply: false, message: "This preview expired. Upload the statement again to review it." };
      case "preview_consumed":
        return {
          ...state, phase: "unknown_result", canApply: false,
          message: "This preview has already had an apply attempt. It may already be in the workbook. Check the ledger before importing this statement again.",
        };
      default:
        return { ...state, phase: "staged", canApply: false, message: result.message };
    }
  }
  if (result instanceof Error) {
    return { ...state, phase: "unknown_result", canApply: false, message: LOST_RESULT };
  }
  const rows = result.included_count === 1 ? "1 row" : `${result.included_count} rows`;
  const refresh = result.refresh_required ? " The local index needs a refresh." : "";
  const done = result.left_out_count > 0
    ? `Applied ${rows} to the workbook, skipped ${result.skipped_count} and left out ${result.left_out_count} for later.`
    : `Applied ${rows} to the workbook and skipped ${result.skipped_count}.`;
  return {
    ...state, phase: "applied", canApply: false, leftOutAfterApply: result.left_out_count,
    message: `${done}${refresh}`,
  };
}

/** The server also refuses Apply when no row is left to import, which is not a missing decision. */
export const NOTHING_TO_IMPORT = "Nothing to import: every row is skipped or left out.";

type StageClient = Pick<ApiClient, "saveDecisions">;
type ApplyClient = Pick<ApiClient, "apply" | "status">;
type WorkbookStatus = components["schemas"]["WorkbookStatus"];

/** Every term chosen on a row that this apply would write. */
function writtenTerms(state: ImportReviewState): (string | null)[] {
  return [...state.rows.values()].filter((r) => r.approved && !r.leftOut)
    .flatMap(({ values: v }) => [v.purposeLeafId, v.flowId, v.merchantId, ...v.tagIds]);
}

export async function stageDecisions(state: ImportReviewState, client: StageClient): Promise<ImportReviewState> {
  assertEditable(state);
  try {
    const updated = await client.saveDecisions(state.previewId, {
      source_fingerprint: state.sourceFingerprint,
      taxonomy_fingerprint: state.taxonomyFingerprint,
      decisions: decisionsFor(state),
      new_entries: state.drafts.usedBy(writtenTerms(state)),
    });
    return {
      ...state, preview: updated, phase: "staged", canApply: updated.can_apply,
      message: updated.can_apply ? "Decisions staged. Review the summary, then apply."
        : reviewCounts(state).included === 0 ? `Decisions staged. ${NOTHING_TO_IMPORT}`
        : "Decisions staged. Some rows still need a decision.",
    };
  } catch (error) {
    if (error instanceof ApiProblem) {
      if (error.code === "stale_preview") return markStale(state);
      if (error.code === "preview_not_found") return onApplyResult(state, error);
      return { ...state, message: error.message };
    }
    return { ...state, message: "The local API could not be reached. Your choices are kept; try staging again." };
  }
}

/**
 * Sends Apply exactly once. A lost response or a consumed preview is never
 * retried: the result is unknown, so the status is read once and the owner
 * checks the ledger.
 */
export async function runApply(
  state: ImportReviewState,
  client: ApplyClient,
  onStatus?: (status: WorkbookStatus) => void,
): Promise<ImportReviewState> {
  if (!applyAllowed(state)) return state;
  let outcome: ApplyResponse | ApiProblem | NetworkError | null;
  try {
    outcome = (await client.apply(state.previewId, {
      confirmed: true,
      source_fingerprint: state.sourceFingerprint,
      taxonomy_fingerprint: state.taxonomyFingerprint,
    })) ?? null;
  } catch (error) {
    outcome = error instanceof ApiProblem ? error : error instanceof TypeError ? error : new TypeError("Apply failed.");
  }
  const next = onApplyResult({ ...state, phase: "applying" }, outcome);
  // Whenever the workbook may have changed, read the status once so the
  // header shows the real index state. Never retry the apply itself.
  if (next.phase === "unknown_result" || next.phase === "applied") {
    const status = await client.status().catch(() => null);
    if (status && onStatus) onStatus(status);
  }
  return next;
}
