import { ApiProblem, type ApiClient } from "../../api/client";
import type { components } from "../../api/types";
import {
  buildFieldEditRequest,
  canApply,
  createEditState,
  editError,
  markChecked,
  setValues,
  type EditState,
} from "./ledger_edit_state";

type Row = components["schemas"]["TransactionRow"];
type Status = components["schemas"]["WorkbookStatus"];

const SERVER_CODES = new Set(["stale_change", "workbook_locked", "unsupported_feature", "change_rejected"]);

function field(form: HTMLElement, id: string, label: string, input: HTMLInputElement, help?: string) {
  const wrapper = document.createElement("div");
  wrapper.className = "field";
  const labelEl = document.createElement("label");
  labelEl.htmlFor = id;
  labelEl.textContent = label;
  input.id = id;
  wrapper.append(labelEl, input);
  if (help) {
    const helpEl = document.createElement("p");
    helpEl.id = `${id}-help`;
    helpEl.className = "help-text";
    helpEl.textContent = help;
    input.setAttribute("aria-describedby", helpEl.id);
    wrapper.append(helpEl);
  }
  form.append(wrapper);
  return input;
}

function input(type: string, value: string): HTMLInputElement {
  const el = document.createElement("input");
  el.type = type;
  el.value = value;
  return el;
}

/**
 * Inline edit of one ledger row: Check validates on the server, and Apply is
 * enabled only for the exact values that passed Check.
 */
export function createLedgerEditForm(options: {
  row: Row;
  rowLabel: string;
  status: Status;
  client: ApiClient;
  onApplied: (message: string) => void;
  onCancel: () => void;
}) {
  let state: EditState = createEditState(options.row, options.status);
  let busy = false;

  const form = document.createElement("form");
  form.className = "ledger-edit-form";
  form.setAttribute("aria-label", "Edit row");
  const heading = document.createElement("h3");
  heading.textContent = `Editing ${options.rowLabel}`;
  heading.tabIndex = -1;
  const controls = document.createElement("fieldset");
  const legend = document.createElement("legend");
  legend.textContent = "Row values";
  controls.append(legend);

  const date = field(controls, "ledger-edit-date", "Date", input("date", state.values.dateIso),
    "Must stay in the month of the row's sheet.");
  const description = field(controls, "ledger-edit-description", "Description", input("text", state.values.description));
  description.maxLength = 1000;
  const income = field(controls, "ledger-edit-income", "Income (KES)", input("text", state.values.income),
    "Leave empty when there is no income on this row.");
  const expense = field(controls, "ledger-edit-expense", "Expense (KES)", input("text", state.values.expense),
    "Leave empty when there is no expense on this row.");
  for (const amount of [income, expense]) amount.inputMode = "decimal";

  const actions = document.createElement("div");
  actions.className = "actions";
  const check = document.createElement("button");
  check.type = "submit";
  check.className = "button";
  check.textContent = "Check";
  const apply = document.createElement("button");
  apply.type = "button";
  apply.className = "button";
  apply.textContent = "Apply";
  const cancel = document.createElement("button");
  cancel.type = "button";
  cancel.className = "button secondary";
  cancel.textContent = "Cancel";
  actions.append(check, apply, cancel);
  controls.append(actions);

  const status = document.createElement("p");
  status.setAttribute("role", "status");
  status.className = "form-status";
  form.append(heading, controls, status);

  const say = (text: string, tone: "ok" | "warn" | "muted") => {
    status.textContent = text;
    status.dataset.tone = tone;
  };

  const render = () => {
    controls.disabled = busy;
    apply.disabled = busy || !canApply(state);
  };

  const read = () => {
    state = setValues(state, { dateIso: date.value, description: description.value, income: income.value, expense: expense.value });
    render();
  };
  form.addEventListener("input", read);

  const failure = (error: unknown) => {
    if (error instanceof ApiProblem && SERVER_CODES.has(error.code)) say(error.message, "warn");
    else if (error instanceof ApiProblem) say(`${error.message} Check the values and try again.`, "warn");
    else say("The local API could not be reached. Your values are kept; try again.", "warn");
  };

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    read();
    const problem = editError(state);
    if (problem !== null) {
      say(problem, "warn");
      return;
    }
    const sent = state;
    busy = true;
    render();
    try {
      const response = await options.client.ledgerChanges(buildFieldEditRequest(sent, "check"));
      // Inputs are locked while busy, so the values checked are the values on screen.
      state = markChecked(sent, response);
      if (response.can_apply) say("Ready to apply: 1 row will change.", "ok");
      else say(response.issues.map((issue) => issue.message).join(" ") || "This edit can't be applied.", "warn");
    } catch (error) {
      failure(error);
    } finally {
      busy = false;
      render();
    }
  });

  apply.addEventListener("click", async () => {
    if (busy || !canApply(state)) return;
    busy = true;
    render();
    try {
      await options.client.ledgerChanges(buildFieldEditRequest(state, "apply"));
      options.onApplied("Row updated.");
    } catch (error) {
      // Any failed apply needs a fresh Check; the typed values stay.
      state = setValues(state, state.values);
      failure(error);
      busy = false;
      render();
    }
  });

  cancel.addEventListener("click", () => options.onCancel());
  render();
  return { element: form, focus: () => heading.focus() };
}
