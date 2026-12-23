import { ApiProblem, apiClient, type ApiClient } from "../../api/client";
import { scrollRegion } from "../../components/table_labels";
import type { components } from "../../api/types";
import { helpDisclosure } from "../../components/help_disclosure";
import { createPageHeader } from "../../components/page_header";
import { appStore } from "../../state/app_state";
import { createLedgerEditForm } from "./ledger_edit_form";
import { createLedgerTable, rowLabel } from "./ledger_table";

type Row = components["schemas"]["TransactionRow"];

export const R_DASHBOARD_URL = "http://127.0.0.1:7878/";
const PAGE_SIZE = 25;

/** Ledger rows, with an inline Edit form for one row at a time. Labels are set on Organize. */
export function createLedgerPage(client: ApiClient = apiClient) {
  const element = document.createElement("section");
  element.className = "ledger-page";
  element.setAttribute("aria-labelledby", "ledger-heading");

  const heading = createPageHeader({ id: "ledger-heading", title: "Ledger", lede: "Your transactions. Edit a row's date, description or amounts." });

  const note = document.createElement("p");
  note.className = "page-note";
  note.append("Set Purpose, Flow, Merchant or Tags on the ");
  const organize = document.createElement("a");
  organize.href = "#organize";
  organize.textContent = "Organize";
  note.append(organize, " page. The ");
  const link = document.createElement("a");
  link.href = R_DASHBOARD_URL;
  link.textContent = "R dashboard";
  note.append(link, " shows analytics only.");

  const search = document.createElement("form");
  search.className = "search-form";
  search.setAttribute("role", "search");
  const searchLabel = document.createElement("label");
  searchLabel.htmlFor = "ledger-search";
  searchLabel.textContent = "Search descriptions";
  const searchInput = document.createElement("input");
  searchInput.id = "ledger-search";
  searchInput.type = "search";
  searchInput.maxLength = 200;
  const searchButton = document.createElement("button");
  searchButton.className = "button";
  searchButton.type = "submit";
  searchButton.textContent = "Search";
  const help = helpDisclosure("search", "Matches text in the transaction description. Leave it empty to show every row.", searchInput);
  search.append(searchLabel, searchInput, searchButton, help.button, help.panel);

  const state = document.createElement("p");
  state.className = "load-state";
  state.setAttribute("role", "status");
  state.setAttribute("aria-live", "polite");

  const editRegion = document.createElement("div");
  editRegion.className = "ledger-edit-region";
  const closeEdit = () => { editRegion.replaceChildren(); };

  const openEdit = async (row: Row, index: number) => {
    // Always fresh: a cached status can predate the last write and start the form stale.
    let status;
    try {
      status = await client.status();
      appStore.set({ status, statusError: null });
    } catch {
      state.textContent = "The local API could not be reached. Check that it is running.";
      state.dataset.tone = "warn";
      return;
    }
    const form = createLedgerEditForm({
      row, rowLabel: rowLabel(index, row), status, client,
      onApplied: (message) => {
        // Close only this form: the owner may have opened another row while the apply ran.
        if (editRegion.firstChild === form.element) closeEdit();
        client.status().then((next) => appStore.set({ status: next, statusError: null }), () => undefined);
        void load(message);
      },
      onCancel: () => closeEdit(),
    });
    editRegion.replaceChildren(form.element);
    form.focus();
  };

  const table = createLedgerTable((row, index) => void openEdit(row, index));
  const pager = document.createElement("nav");
  pager.className = "pager";
  pager.setAttribute("aria-label", "Ledger pages");
  const prev = document.createElement("button");
  prev.className = "button secondary";
  prev.type = "button";
  prev.textContent = "Previous page";
  const pageText = document.createElement("span");
  const next = document.createElement("button");
  next.className = "button secondary";
  next.type = "button";
  next.textContent = "Next page";
  pager.append(prev, pageText, next);

  const tableRegion = scrollRegion(table.element);
  element.append(heading, note, search, state, editRegion, tableRegion, pager);

  let page = 1;
  let query = "";
  let request = 0;

  const load = async (done?: string) => {
    const mine = ++request;
    state.textContent = "Loading transactions…";
    state.dataset.tone = "muted";
    prev.disabled = next.disabled = true;
    try {
      const result = await client.transactions({ page, page_size: PAGE_SIZE, q: query || undefined });
      if (mine !== request) return;
      const pages = Math.max(1, Math.ceil(result.total / PAGE_SIZE));
      table.update(result.items, `Ledger transactions, page ${result.page} of ${pages}`);
      tableRegion.hidden = result.items.length === 0;
      pageText.textContent = `Page ${result.page} of ${pages} · ${result.total} rows`;
      prev.disabled = page <= 1;
      next.disabled = page >= pages;
      if (result.total === 0) {
        state.textContent = query
          ? "No transactions match this search."
          : "No transactions yet. Import a statement to add rows.";
        state.dataset.tone = "muted";
      } else {
        state.textContent = `${done ? `${done} ` : ""}Showing ${result.items.length} of ${result.total} transactions.`;
        state.dataset.tone = "ok";
      }
    } catch (error) {
      if (mine !== request) return;
      state.textContent = (done ? `${done} The rows could not be reloaded. ` : "") + (error instanceof ApiProblem
        ? `${error.message} Refresh from the workbook if the index is stale.`
        : "The local API could not be reached. Check that it is running.");
      state.dataset.tone = "warn";
    }
  };

  search.addEventListener("submit", (event) => {
    event.preventDefault();
    query = searchInput.value.trim();
    page = 1;
    void load();
  });
  // Paging or searching closes an open edit: its row may leave the page.
  search.addEventListener("submit", () => closeEdit());
  prev.addEventListener("click", () => { closeEdit(); page -= 1; void load(); });
  next.addEventListener("click", () => { closeEdit(); page += 1; void load(); });
  // The workbook may have changed: an open form would hold a stale fingerprint and row.
  window.addEventListener("finance:refreshed", () => { closeEdit(); void load(); });

  return { element, load };
}
