import type { components } from "../../api/types";
import { labelCells } from "../../components/table_labels";
import { formatSignedKes } from "../../format/money";
import { createClassificationForm, type ClassificationForm } from "../review/classification_form";
import type { ClassificationValues, DuplicateChoice } from "../review/review_state";
import { filterRows, isUnresolved, type RowFilter } from "./bulk_review";
import type { DraftStore } from "../../state/taxonomy_drafts";
import type { ImportReviewState } from "./import_state";

type Row = components["schemas"]["ImportRow"];
type Taxonomy = components["schemas"]["TaxonomyResponse"];
type Suggestion = components["schemas"]["Suggestion"];

export interface Labels {
  purpose(id: string | null): string;
  flow(id: string | null): string;
  merchant(id: string | null): string;
  tag(id: string): string;
}

export function describeValues(labels: Labels, v: ClassificationValues): string {
  const parts = [`Purpose: ${labels.purpose(v.purposeLeafId)}`];
  if (v.flowId) parts.push(`Flow: ${labels.flow(v.flowId)}`);
  if (v.merchantId) parts.push(`Merchant: ${labels.merchant(v.merchantId)}`);
  if (v.tagIds.length) parts.push(`Tags: ${v.tagIds.map((t) => labels.tag(t)).join(", ")}`);
  return parts.join(" · ");
}

function suggestionText(labels: Labels, s: Suggestion): string {
  const source = s.assignment_method === "approved_rule" ? "approved rule" : "local model";
  const confidence = s.confidence === null ? "" : ` (${Math.round(s.confidence * 100)}%)`;
  const values = describeValues(labels, {
    purposeLeafId: s.purpose_leaf_id, flowId: s.flow_id, tagIds: s.tag_ids, merchantId: s.merchant_id, duplicate: null,
  });
  return `Suggested by ${source}${confidence}: ${values}. Review before approving.`;
}

export interface RowHandlers {
  onSelect(id: string, selected: boolean): void;
  onValues(id: string, values: ClassificationValues, approved: boolean): void;
  onDuplicate(id: string, choice: DuplicateChoice): void;
  onUseSuggestion(id: string): void;
  onLeaveOut(id: string, leftOut: boolean): void;
  /** Purpose IDs chosen by the page's other forms, given the asking form's own, so no row form adds a level under one. */
  purposeInUse?: (own: string | null) => ReadonlySet<string>;
}

interface RowView {
  tr: HTMLTableRowElement;
  select: HTMLInputElement;
  form: ClassificationForm;
  approve: HTMLInputElement;
  state: HTMLElement;
  duplicates: HTMLInputElement[];
  leave: HTMLInputElement;
  use: HTMLButtonElement | null;
}

/** One table per preview. Controls are built once and synced in place. */
export function createImportTable(preview: components["schemas"]["ImportPreview"], taxonomy: () => Taxonomy, drafts: DraftStore, labels: Labels, handlers: RowHandlers) {
  const table = document.createElement("table");
  table.className = "import-table responsive";
  const caption = table.createCaption();
  const head = table.createTHead().insertRow();
  for (const name of ["Select", "Date", "Description", "Amount", "Suggestion", "Your decision"]) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = name;
    head.append(th);
  }
  const body = table.createTBody();
  const views = new Map<string, RowView>();

  for (const row of preview.rows) {
    const id = row.transaction_id;
    const tr = body.insertRow();
    tr.dataset.transactionId = id;

    const select = document.createElement("input");
    select.type = "checkbox";
    select.setAttribute("aria-label", `Select ${row.date_iso} ${row.description}`);
    select.addEventListener("change", () => handlers.onSelect(id, select.checked));
    tr.insertCell().append(select);

    tr.insertCell().textContent = row.date_iso;
    const description = tr.insertCell();
    description.className = "description";
    description.textContent = row.description;
    const amount = tr.insertCell();
    amount.className = "amount";
    amount.textContent = formatSignedKes(row.income_minor, row.expense_minor);

    const suggestionCell = tr.insertCell();
    const suggestionBox = document.createElement("div");
    suggestionBox.className = row.suggestion ? "suggestion" : "suggestion abstained";
    suggestionBox.textContent = row.suggestion
      ? suggestionText(labels, row.suggestion)
      : `No suggestion: ${row.abstention_reason ?? "no evidence."}`;
    suggestionCell.append(suggestionBox);
    let use: HTMLButtonElement | null = null;
    if (row.suggestion?.purpose_leaf_id) {
      use = document.createElement("button");
      use.type = "button";
      use.className = "button secondary small";
      use.textContent = "Use this suggestion";
      use.addEventListener("click", () => handlers.onUseSuggestion(id));
      suggestionCell.append(use);
    }

    const decision = tr.insertCell();
    decision.className = "decision";
    const state = document.createElement("p");
    state.className = "row-state";
    const duplicates: HTMLInputElement[] = [];
    if (row.duplicate_candidate) {
      const group = document.createElement("fieldset");
      group.className = "duplicate-choice";
      const legend = document.createElement("legend");
      legend.textContent = `Possible duplicate (matches on ${row.duplicate_evidence.join(", ") || "existing row"}). Import or skip?`;
      group.append(legend);
      for (const value of ["import", "skip"] as const) {
        const label = document.createElement("label");
        const radio = document.createElement("input");
        radio.type = "radio";
        radio.name = `dup-${id}`;
        radio.value = value;
        radio.addEventListener("change", () => radio.checked && handlers.onDuplicate(id, value));
        label.append(radio, value === "import" ? " Import" : " Skip");
        group.append(label);
        duplicates.push(radio);
      }
      decision.append(group);
    }
    const approveLabel = document.createElement("label");
    approveLabel.className = "approve";
    const approve = document.createElement("input");
    approve.type = "checkbox";
    approveLabel.append(approve, " I approve this classification");
    const form = createClassificationForm(taxonomy, { purposeLeafId: null, flowId: null, tagIds: [], merchantId: null, duplicate: null },
      (values) => handlers.onValues(id, values, approve.checked), { drafts, purposeInUse: handlers.purposeInUse });
    approve.addEventListener("change", () => handlers.onValues(id, form.values(), approve.checked));
    const leaveLabel = document.createElement("label");
    leaveLabel.className = "leave-out";
    const leave = document.createElement("input");
    leave.type = "checkbox";
    leave.addEventListener("change", () => handlers.onLeaveOut(id, leave.checked));
    leaveLabel.append(leave, " Leave out for now");
    decision.append(state, form.element, approveLabel, leaveLabel);
    views.set(id, { tr, select, form, approve, state, duplicates, leave, use });
  }

  const sync = (review: ImportReviewState, filter: RowFilter, month: string | null) => {
    const shown = new Set(filterRows(review, filter, month).map((r) => r.transaction_id));
    const locked = review.phase !== "editing" && review.phase !== "staged";
    for (const row of review.preview.rows) {
      const view = views.get(row.transaction_id)!;
      const choice = review.rows.get(row.transaction_id)!;
      view.tr.hidden = !shown.has(row.transaction_id);
      view.select.checked = review.selected.has(row.transaction_id);
      const current = view.form.values();
      if (JSON.stringify(current) !== JSON.stringify(choice.values)) view.form.setValues(choice.values);
      view.approve.checked = choice.approved;
      for (const radio of view.duplicates) radio.checked = radio.value === choice.values.duplicate;
      const skipped = choice.values.duplicate === "skip";
      const out = choice.leftOut;
      view.tr.classList.toggle("skipped", skipped);
      view.tr.classList.toggle("left-out", out);
      view.leave.checked = out;
      view.leave.disabled = locked;
      // An approved row is locked; unticking I approve unlocks it.
      view.form.element.disabled = locked || skipped || out || choice.approved;
      if (view.use) view.use.disabled = view.form.element.disabled;
      view.approve.disabled = locked || skipped || out || choice.values.purposeLeafId === null;
      view.select.disabled = locked;
      for (const radio of view.duplicates) radio.disabled = locked || out;
      view.state.textContent = out ? "Left out: not imported this time. Continue brings it back."
        : skipped ? "Skipped: this row will not be imported."
        : isUnresolved(review, row) ? "Needs a decision." : "Approved.";
      view.state.dataset.tone = out || skipped ? "muted" : isUnresolved(review, row) ? "warn" : "ok";
    }
    const inLedger = filterRows(review, "ledger").length;
    caption.textContent = `Statement rows: showing ${shown.size} of ${review.preview.rows.length}${inLedger ? ` · ${inLedger} already in the ledger` : ""}`;
    labelCells(table);
  };

  return { element: table, sync };
}
