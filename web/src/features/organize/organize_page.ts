import { ApiProblem, apiClient, type ApiClient } from "../../api/client";
import type { components } from "../../api/types";
import { createDraftList } from "../../components/draft_list";
import { helpDisclosure } from "../../components/help_disclosure";
import { formatKes } from "../../format/money";
import { appStore } from "../../state/app_state";
import { createDraftStore } from "../../state/taxonomy_drafts";
import { suggestionValues } from "../import/bulk_review";
import { describeEntry, labelsFor } from "../import/import_page";
import { describeValues } from "../import/import_table";
import { createClassificationForm } from "../review/classification_form";
import type { ClassificationValues } from "../review/review_state";
import {
  applyErrorMessage, buildLedgerChange, canApply, choiceFor, clearSelection, createOrganizeState, invalidateCheck, isReady, markChecked,
  needsReplaceNote, reloadFailedMessage, selectGroup, selectionSummary, setValues, withPage, type OrganizeState,
} from "./organize_state";

type Schemas = components["schemas"];
type Taxonomy = Schemas["TaxonomyResponse"];
type Group = Schemas["LabelGroupOut"];
type Filter = "needs_review" | "all";

const PAGE_SIZE = 25;
const STALE = "The workbook changed. Reload the groups, then check again.";
const EMPTY_TAXONOMY: Taxonomy = { purpose_tree: [], flow_choices: [], tag_choices: [], merchant_choices: [], taxonomy_fingerprint: "" };

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

function el<K extends keyof HTMLElementTagNameMap>(tag: K, className?: string, text?: string) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function button(text: string, secondary = false) {
  const b = el("button", secondary ? "button secondary" : "button", text);
  b.type = "button";
  return b;
}

/** Label ledger rows by description group: choose once, check, then apply. */
export function createOrganizePage(client: ApiClient = apiClient) {
  const element = el("section", "organize-page");
  element.setAttribute("aria-labelledby", "organize-heading");
  const heading = el("h2", undefined, "Organize");
  heading.id = "organize-heading";
  const note = el("p", "page-note",
    "Rows with the same description form a group. Choose values once, check them, then apply them to every row in the selected groups.");

  const message = el("p", "load-state");
  message.setAttribute("role", "status");
  message.setAttribute("aria-live", "polite");
  const unidentified = el("p", "help-text");
  unidentified.hidden = true;

  // Every control sits in one fieldset, so a request in flight disables them all at once.
  const controls = el("fieldset", "organize-controls");

  const search = el("form", "search-form");
  search.setAttribute("role", "search");
  const searchLabel = el("label", undefined, "Search descriptions");
  const searchInput = el("input");
  searchInput.id = "organize-search";
  searchInput.type = "search";
  searchInput.maxLength = 120; // the server limit
  searchLabel.htmlFor = searchInput.id;
  const searchButton = el("button", "button", "Search");
  searchButton.type = "submit";
  const filterLabel = el("label", undefined, "Show");
  const filterSelect = el("select");
  filterSelect.id = "organize-filter";
  filterLabel.htmlFor = filterSelect.id;
  filterSelect.append(new Option("Needs labels", "needs_review"), new Option("All groups", "all"));
  const searchHelp = helpDisclosure("group search",
    "Matches text in the description. Needs labels shows groups with unlabelled rows; All groups also shows labelled ones.", searchInput);
  search.append(searchLabel, searchInput, searchButton, filterLabel, filterSelect, searchHelp.button, searchHelp.panel);

  const table = el("table", "ledger-table organize-table");
  const caption = table.createCaption();
  caption.textContent = "Description groups";
  const headRow = table.createTHead().insertRow();
  for (const name of ["Select", "Description", "Rows", "Spend", "Current values", "Suggestion"]) {
    const th = el("th", name === "Spend" ? "amount" : undefined, name);
    th.scope = "col";
    headRow.append(th);
  }
  const body = table.createTBody();

  const pager = el("nav", "pager");
  pager.setAttribute("aria-label", "Group pages");
  const prev = button("Previous page", true);
  const pageText = el("span");
  const next = button("Next page", true);
  pager.append(prev, pageText, next);

  const panel = el("section", "summary");
  panel.setAttribute("aria-labelledby", "organize-apply-heading");
  const panelHeading = el("h3", undefined, "Label the selected groups");
  panelHeading.id = "organize-apply-heading";
  const selectedCount = el("p", "selected-count");
  const drafts = createDraftStore();
  let taxonomy: Taxonomy = EMPTY_TAXONOMY;
  const withDrafts = () => drafts.withDrafts(taxonomy);
  const labels = labelsFor(withDrafts);
  const blank: ClassificationValues = { purposeLeafId: null, flowId: null, tagIds: [], merchantId: null, duplicate: null };
  const chosenPurpose = (): ReadonlySet<string> => new Set(state?.values.purposeLeafId ? [state.values.purposeLeafId] : []);
  const form = createClassificationForm(() => taxonomy, blank, (values) => edit((s) => setValues(s, values)), { drafts, purposeInUse: chosenPurpose });
  const draftList = createDraftList(drafts, (e) => describeEntry(taxonomy, drafts.entries())(e));
  const replaceNote = el("p", "help-text", "Applying replaces the existing labels on these rows.");
  const check = button("Check");
  const apply = button("Apply");
  const reload = button("Reload groups", true);
  reload.hidden = true;
  const summary = el("p", "check-summary");
  summary.setAttribute("aria-live", "polite");
  const issues = el("ul", "issues");
  panel.append(panelHeading, selectedCount, form.element, draftList.element, summary, issues, replaceNote, check, apply, reload);

  controls.append(search, table, pager, panel);
  element.append(heading, note, message, unidentified, controls);

  let state: OrganizeState | null = null;
  let filter: Filter = "needs_review";
  let query = "";
  let page = 1;
  let busy = false;
  let request = 0;

  const say = (text: string, tone: "ok" | "warn" | "muted") => {
    message.textContent = text;
    message.dataset.tone = tone;
  };

  const clearCheckResult = () => {
    summary.textContent = "";
    issues.replaceChildren();
  };

  const renderControls = () => {
    controls.disabled = busy;
    const s = state;
    const { groups, rows } = s ? selectionSummary(s) : { groups: 0, rows: 0 };
    selectedCount.textContent = `${plural(groups, "group", "groups")} selected (${plural(rows, "row", "rows")})`;
    replaceNote.hidden = !s || !needsReplaceNote(s);
    check.disabled = !s || !isReady(s);
    apply.disabled = !s || !canApply(s, drafts);
    for (const tr of body.rows) {
      const box = tr.querySelector<HTMLInputElement>("input[type=checkbox]")!;
      box.checked = !!s && choiceFor(s, tr.dataset.groupKey!).selected;
    }
  };

  /** Any edit voids the last check: its summary no longer describes the request. */
  function edit(change: (s: OrganizeState) => OrganizeState) {
    if (!state) return;
    state = change(state);
    clearCheckResult();
    renderControls();
  }

  const currentText = (g: Group) => {
    if (g.status === "unlabeled") return "—";
    if (g.mixed) return "Mixed";
    const text = describeValues(labels, { purposeLeafId: g.purpose_leaf_id, flowId: g.flow_id, tagIds: g.tag_ids, merchantId: g.merchant_id, duplicate: null });
    return g.status === "partial" ? `Some rows: ${text}` : text;
  };

  const renderRows = (items: Group[]) => {
    body.replaceChildren();
    for (const g of items) {
      const tr = body.insertRow();
      tr.dataset.groupKey = g.group_key;
      const description = g.sample_description || "(no description)";
      const box = el("input");
      box.type = "checkbox";
      box.setAttribute("aria-label", `Select ${description}`);
      box.addEventListener("change", () => edit((s) => selectGroup(s, g, box.checked)));
      tr.insertCell().append(box);
      tr.insertCell().textContent = description;
      tr.insertCell().textContent = String(g.count);
      const spend = tr.insertCell();
      spend.className = "amount";
      spend.textContent = formatKes(g.expense_minor);
      tr.insertCell().textContent = currentText(g);
      const cell = tr.insertCell();
      const s = g.suggestion;
      const box2 = el("div", s ? "suggestion" : "suggestion abstained");
      if (s) {
        const method = s.assignment_method === "approved_rule" ? "Rule" : "Model";
        const confidence = s.confidence === null ? "" : ` (${Math.round(s.confidence * 100)}%)`;
        box2.textContent = `${method}${confidence}: ${describeValues(labels, suggestionValues(s))}`;
      } else {
        box2.textContent = g.abstention_reason ? `No suggestion: ${g.abstention_reason}` : "—";
      }
      cell.append(box2);
      if (s?.purpose_leaf_id) {
        const use = button("Use suggestion", true);
        use.classList.add("small");
        use.setAttribute("aria-label", `Use suggestion for ${description}`);
        // Fills the shared form only; nothing is selected or approved.
        use.addEventListener("click", () => {
          form.setValues(suggestionValues(s));
          edit((st) => setValues(st, form.values()));
        });
        cell.append(use);
      }
    }
  };

  /**
   * Loads taxonomy and one page of groups. Selection, form values and drafts are kept.
   * `done` reports a write that already succeeded; it stays on screen even if the reload fails.
   */
  const load = async (done?: string): Promise<void> => {
    const mine = ++request;
    busy = true;
    renderControls();
    if (done) say(done, "ok");
    else say("Loading groups…", "muted");
    try {
      const [tax, result] = await Promise.all([
        client.taxonomy(),
        client.labelGroups({ status: filter, q: query || undefined, page, page_size: PAGE_SIZE }),
      ]);
      if (mine !== request) return;
      // The page emptied under us (for example, the last groups were labelled): go to the last page.
      const last = Math.max(1, Math.ceil(result.total / result.page_size));
      if (result.items.length === 0 && result.total > 0 && page > last) {
        page = last;
        return load(done);
      }
      taxonomy = tax;
      state = state ? withPage(state, result) : createOrganizeState(result);
      // Drop form values the reloaded taxonomy no longer offers.
      const before = JSON.stringify(form.values());
      form.setValues(form.values());
      if (JSON.stringify(form.values()) !== before) state = setValues(state, form.values());
      renderRows(result.items);
      table.hidden = result.items.length === 0;
      const pages = Math.max(1, Math.ceil(result.total / result.page_size));
      caption.textContent = `Description groups, page ${result.page} of ${pages}`;
      pageText.textContent = `Page ${result.page} of ${pages} · ${plural(result.total, "group", "groups")}`;
      prev.disabled = page <= 1;
      next.disabled = page >= pages;
      const k = result.unidentified_count;
      unidentified.hidden = k === 0;
      unidentified.textContent = `${plural(k, "row has", "rows have")} no Transaction ID and can't be labelled here yet.`;
      reload.hidden = true;
      if (done) say(done, "ok");
      else if (result.total === 0) {
        say(query ? "No groups match this search." : filter === "needs_review" ? "Every group is labelled." : "No ledger rows can be labelled yet.", "muted");
      } else say(`Showing ${result.items.length} of ${result.total} groups.`, "ok");
    } catch (error) {
      if (mine !== request) return;
      if (done) {
        say(reloadFailedMessage(done), "warn");
        reload.hidden = false;
        return;
      }
      say(error instanceof ApiProblem
        ? `${error.message} Refresh from the workbook if the index is stale.`
        : "The local API could not be reached. Check that it is running.", "warn");
    } finally {
      if (mine === request) {
        busy = false;
        renderControls();
      }
    }
  };

  const showStale = () => {
    say(STALE, "warn");
    reload.hidden = false;
  };

  check.addEventListener("click", async () => {
    if (!state || !isReady(state)) return;
    const pending = buildLedgerChange(state, drafts, "check");
    busy = true;
    clearCheckResult();
    renderControls();
    say("Checking…", "muted");
    try {
      const result = await client.ledgerChanges(pending);
      state = markChecked(state, drafts, result);
      for (const issue of result.issues) {
        issues.append(el("li", `issue ${issue.severity}`, `${issue.severity === "error" ? "Blocking" : "Note"}: ${issue.message}`));
      }
      if (result.can_apply) {
        const groups = selectionSummary(state).groups;
        summary.textContent = `${plural(result.affected_transaction_count, "row", "rows")} in ${plural(groups, "group", "groups")} will be labelled; ${plural(result.new_entry_count, "new entry", "new entries")} will be created.`;
        say("Check passed. Review the summary, then apply.", "ok");
      } else if (result.issues.some((i) => i.code === "stale_change")) {
        showStale();
      } else {
        summary.textContent = "These changes cannot be applied yet. Fix the issues below, then check again.";
        say("Check found issues.", "warn");
      }
    } catch (error) {
      say(error instanceof ApiProblem ? error.message : "The local API could not be reached. Check that it is running.", "warn");
    } finally {
      busy = false;
      renderControls();
    }
  });

  apply.addEventListener("click", async () => {
    if (!state || !canApply(state, drafts)) return;
    const pending = buildLedgerChange(state, drafts, "apply");
    busy = true;
    renderControls();
    say("Applying…", "muted");
    try {
      const result = await client.ledgerChanges(pending);
      state = clearSelection(state);
      clearCheckResult();
      const index = result.cache_status === "rebuild_required" ? " Refresh from the workbook to update the index." : "";
      // Reload first: the new entries now exist server-side, so clearing the drafts keeps them in the form.
      await load(`Labelled ${plural(result.affected_transaction_count, "row", "rows")}.${index}`);
      drafts.clear();
      client.status().then((status) => appStore.set({ status, statusError: null }), () => undefined);
      window.dispatchEvent(new CustomEvent("finance:refreshed"));
    } catch (error) {
      state = invalidateCheck(state);
      if (error instanceof ApiProblem && error.code === "stale_change") showStale();
      else say(applyErrorMessage(error), "warn");
      clearCheckResult();
    } finally {
      busy = false;
      renderControls();
    }
  });

  drafts.subscribe(() => {
    // A removed draft must leave the form, so its ID is never sent.
    form.setValues(form.values());
    edit((s) => setValues(s, form.values()));
  });
  reload.addEventListener("click", () => void load());
  search.addEventListener("submit", (event) => {
    event.preventDefault();
    query = searchInput.value.trim();
    page = 1;
    void load();
  });
  filterSelect.addEventListener("change", () => {
    filter = filterSelect.value as Filter;
    page = 1;
    void load();
  });
  prev.addEventListener("click", () => { page -= 1; void load(); });
  next.addEventListener("click", () => { page += 1; void load(); });

  renderControls();
  return { element, load: () => load() };
}
