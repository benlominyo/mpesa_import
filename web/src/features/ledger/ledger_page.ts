import { ApiProblem, apiClient, type ApiClient } from "../../api/client";
import { helpDisclosure } from "../../components/help_disclosure";
import { createLedgerTable } from "./ledger_table";

export const R_DASHBOARD_URL = "http://127.0.0.1:7878/";
const PAGE_SIZE = 25;

/** Read-only ledger. Row edits stay in the R dashboard this iteration. */
export function createLedgerPage(client: ApiClient = apiClient) {
  const element = document.createElement("section");
  element.className = "ledger-page";
  element.setAttribute("aria-labelledby", "ledger-heading");

  const heading = document.createElement("h2");
  heading.id = "ledger-heading";
  heading.textContent = "Ledger";

  const note = document.createElement("p");
  note.className = "page-note";
  note.append("This view is read-only. To set Purpose, Flow, Merchant or Tags, use ");
  const organize = document.createElement("a");
  organize.href = "#organize";
  organize.textContent = "Organize";
  note.append(organize, ". To edit dates, descriptions or amounts, use the ");
  const link = document.createElement("a");
  link.href = R_DASHBOARD_URL;
  link.textContent = "R dashboard";
  note.append(link, ".");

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

  const table = createLedgerTable();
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

  element.append(heading, note, search, state, table.element, pager);

  let page = 1;
  let query = "";
  let request = 0;

  const load = async () => {
    const mine = ++request;
    state.textContent = "Loading transactions…";
    state.dataset.tone = "muted";
    prev.disabled = next.disabled = true;
    try {
      const result = await client.transactions({ page, page_size: PAGE_SIZE, q: query || undefined });
      if (mine !== request) return;
      const pages = Math.max(1, Math.ceil(result.total / PAGE_SIZE));
      table.update(result.items, `Ledger transactions, page ${result.page} of ${pages}`);
      table.element.hidden = result.items.length === 0;
      pageText.textContent = `Page ${result.page} of ${pages} · ${result.total} rows`;
      prev.disabled = page <= 1;
      next.disabled = page >= pages;
      if (result.total === 0) {
        state.textContent = query
          ? "No transactions match this search."
          : "No transactions in the index. Refresh from the workbook to load them.";
        state.dataset.tone = "muted";
      } else {
        state.textContent = `Showing ${result.items.length} of ${result.total} transactions.`;
        state.dataset.tone = "ok";
      }
    } catch (error) {
      if (mine !== request) return;
      state.textContent = error instanceof ApiProblem
        ? `${error.message} Refresh from the workbook if the index is stale.`
        : "The local API could not be reached. Check that it is running.";
      state.dataset.tone = "warn";
    }
  };

  search.addEventListener("submit", (event) => {
    event.preventDefault();
    query = searchInput.value.trim();
    page = 1;
    void load();
  });
  prev.addEventListener("click", () => { page -= 1; void load(); });
  next.addEventListener("click", () => { page += 1; void load(); });
  window.addEventListener("finance:refreshed", () => void load());

  return { element, load };
}
