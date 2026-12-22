import type { components } from "../../api/types";
import { parseKesToMinor } from "../../format/money";

type Schemas = components["schemas"];
type Row = Schemas["TransactionRow"];
type Status = Schemas["WorkbookStatus"];
export type LedgerChangeRequest = Schemas["LedgerChangeRequest"];
type LedgerChangeResponse = Schemas["LedgerChangeResponse"];

/** What the owner typed. Amounts stay text until they are parsed for a request. */
export interface EditValues {
  dateIso: string;
  description: string;
  income: string;
  expense: string;
}

export interface EditState {
  row: Row;
  values: EditValues;
  sourceFingerprint: string;
  taxonomyFingerprint: string;
  /** The request a clean Check validated; null until then or after any change. */
  checkedSignature: string | null;
}

const AMOUNT_ERROR = "Amounts must be numbers like 1,250.00, with at most two decimals.";

function minorText(minor: number | null): string {
  if (minor === null) return "";
  const whole = Math.floor(minor / 100);
  return `${whole}.${String(minor % 100).padStart(2, "0")}`;
}

export function createEditState(row: Row, status: Status): EditState {
  return {
    row,
    values: { dateIso: row.date_iso, description: row.description, income: minorText(row.income_minor), expense: minorText(row.expense_minor) },
    sourceFingerprint: status.fingerprint ?? "",
    taxonomyFingerprint: status.taxonomy_fingerprint ?? "",
    checkedSignature: null,
  };
}

export function setValues(state: EditState, values: EditValues): EditState {
  return { ...state, values, checkedSignature: null };
}

/** A client-side reason the values can't be sent yet; the server validates everything again. */
export function editError(state: EditState): string | null {
  const { dateIso, description, income, expense } = state.values;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(dateIso)) return "Enter a date.";
  if (description.trim() === "") return "Enter a description.";
  if (parseKesToMinor(income) === "invalid" || parseKesToMinor(expense) === "invalid") return AMOUNT_ERROR;
  return null;
}

export function buildFieldEditRequest(state: EditState, mode: "check" | "apply"): LedgerChangeRequest {
  const problem = editError(state);
  if (problem !== null) throw new Error(problem);
  const { dateIso, description, income, expense } = state.values;
  return {
    mode,
    source_fingerprint: state.sourceFingerprint,
    taxonomy_fingerprint: state.taxonomyFingerprint,
    new_entries: [],
    label_changes: [],
    field_edits: [{
      transaction_id: state.row.transaction_id,
      date_iso: dateIso,
      description,
      income_minor: parseKesToMinor(income) as number | null,
      expense_minor: parseKesToMinor(expense) as number | null,
    }],
  };
}

const signature = (state: EditState) => JSON.stringify(buildFieldEditRequest(state, "check"));

export function markChecked(state: EditState, response: LedgerChangeResponse): EditState {
  return { ...state, checkedSignature: response.can_apply ? signature(state) : null };
}

/** Apply sends exactly what the last clean Check validated. */
export function canApply(state: EditState): boolean {
  return state.checkedSignature !== null && editError(state) === null && state.checkedSignature === signature(state);
}
