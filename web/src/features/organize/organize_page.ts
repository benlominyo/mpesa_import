import { ApiProblem, apiClient, type ApiClient } from "../../api/client";
import { createPageHeader } from "../../components/page_header";
import { createStatusChip } from "../../components/status_chip";
import { labelCells, scrollRegion } from "../../components/table_labels";
import type { components } from "../../api/types";
import { createDraftList } from "../../components/draft_list";
import { helpDisclosure } from "../../components/help_disclosure";
import { formatSignedKes } from "../../format/money";
import { createDraftStore, purposesHeldByOthers } from "../../state/taxonomy_drafts";
import { suggestionValues } from "../import/bulk_review";
import { describeEntry, labelsFor } from "../import/import_page";
import { describeValues } from "../import/import_table";
import { createClassificationForm } from "../review/classification_form";
import type { ClassificationValues } from "../review/review_state";
import { bindOrganizeActions, type Tone } from "./organize_actions";
import {
  canApply, choiceFor, clampPage, createOrganizeState, isReady, reloadFailedMessage, selectGroup, selectionLimitMessage,
  selectionSummary, setValues, withPage, type OrganizeState,
} from "./organize_state";
import { createSavedTerms } from "./saved_terms";

type Schemas = components["schemas"];
type Taxonomy = Schemas["TaxonomyResponse"];
type Group = Schemas["LabelGroupOut"];
type Filter = "needs_review" | "all";

const PAGE_SIZE = 25;
const STALE = "The workbook changed. Reload the groups, then check again.";
const NO_DESCRIPTION = "These rows have no usable description, so they can't be labelled as a group.";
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
  const heading = createPageHeader({ id: "organize-heading", title: "Organize", lede: "Label rows that share a description, all at once." });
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

  const table = el("table", "ledger-table organize-table responsive");
  const caption = table.createCaption();
  caption.textContent = "Description groups";
  const headRow = table.createTHead().insertRow();
  for (const name of ["Select", "Description", "Rows", "Amount", "Current values", "Suggestion"]) {
    const th = el("th", name === "Amount" ? "amount" : undefined, name);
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
  let visible: Group[] = [];
  // A visible, unselected group's pending suggestion is held by another row; selected groups are being relabelled.
  // One copy of the form's own Purpose is exempt, as on the import page.
  const suggestedPurposes = (own: string | null): ReadonlySet<string> => purposesHeldByOthers(
    visible.flatMap((g) => (g.suggestion?.purpose_leaf_id && !state?.selected.has(g.group_key) ? [g.suggestion.purpose_leaf_id] : [])),
    own,
  );
  const form = createClassificationForm(() => taxonomy, blank, (values) => edit((s) => setValues(s, values)), { drafts, purposeInUse: suggestedPurposes });
  const draftList = createDraftList(drafts, (e) => describeEntry(taxonomy, drafts.entries())(e));
  const replaceNote = el("p", "help-text", "Applying replaces any Purpose, Flow and Tags already on these rows.");
  const check = button("Check");
  const apply = button("Apply");
  const reload = button("Reload groups", true);
  reload.hidden = true;
  const summary = el("p", "check-summary");
  summary.setAttribute("aria-live", "polite");
  const issues = el("ul", "issues");
  const limitNote = el("p", "help-text");
  limitNote.setAttribute("role", "status");
  panel.append(panelHeading, selectedCount, form.element, draftList.element, summary, issues, replaceNote, limitNote, check, apply, reload);

  const savedTerms = createSavedTerms({
    client,
    say: (text, tone) => {
      say(text, tone);
      // The message sits above a long list, so a refusal could go unseen.
      if (tone === "warn") message.scrollIntoView?.({ block: "center" });
    },
    setBusy: (on) => { busy = on; renderControls(); },
    // The workbook changed, so the last check no longer describes it.
    reload: (done) => { clearCheckResult(); return load(done); },
  });
  controls.append(savedTerms.element, search, scrollRegion(table), pager, panel);
  element.append(heading, note, message, unidentified, controls);

  let state: OrganizeState | null = null;
  let filter: Filter = "needs_review";
  let query = "";
  let page = 1;
  let busy = false;
  let request = 0;
  // Set when the reload after an apply failed: the applied drafts now exist server-side and must go on the next good load.
  let clearDraftsOnReload = false;

  const say = (text: string, tone: Tone) => {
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
    replaceNote.hidden = groups === 0;
    limitNote.textContent = (s && selectionLimitMessage(s)) ?? "";
    check.disabled = !s || !isReady(s);
    apply.disabled = !s || !canApply(s, drafts);
    for (const tr of body.rows) {
      const box = tr.querySelector<HTMLInputElement>("input[type=checkbox]")!;
      box.checked = !!s && choiceFor(s, tr.dataset.groupKey!).selected;
      box.disabled = tr.dataset.bulk === "false";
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
    // A row can keep its Flow and Tags after its Purpose was deleted.
    if (g.status === "unlabeled" && !g.flow_id && !g.merchant_id && g.tag_ids.length === 0) return "—";
    if (g.mixed) return "Mixed";
    const text = describeValues(labels, { purposeLeafId: g.purpose_leaf_id, flowId: g.flow_id, tagIds: g.tag_ids, merchantId: g.merchant_id, duplicate: null });
    return g.status === "partial" ? `Some rows: ${text}` : text;
  };

  const renderRows = (items: Group[]) => {
    body.replaceChildren();
    visible = items;
    for (const g of items) {
      const tr = body.insertRow();
      tr.dataset.groupKey = g.group_key;
      tr.dataset.bulk = String(g.bulk_labelable);
      const description = g.sample_description || "(no description)";
      const box = el("input");
      box.type = "checkbox";
      box.setAttribute("aria-label", `Select ${description}`);
      box.addEventListener("change", () => edit((s) => selectGroup(s, g, box.checked)));
      box.disabled = !g.bulk_labelable;
      tr.insertCell().append(box);
      const descriptionCell = tr.insertCell();
      descriptionCell.textContent = description;
      if (!g.bulk_labelable) descriptionCell.append(el("p", "help-text", NO_DESCRIPTION));
      tr.insertCell().textContent = String(g.count);
      const spend = tr.insertCell();
      spend.className = "amount";
      spend.textContent = formatSignedKes(g.income_minor || null, g.expense_minor || null);
      const current = tr.insertCell();
      if (g.status === "unlabeled") current.textContent = currentText(g);
      else current.append(createStatusChip(g.mixed || g.status === "partial" ? "attention" : "approved", currentText(g)));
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
    labelCells(table);
  };

  /**
   * Loads taxonomy and one page of groups. Selection, form values and drafts are kept.
   * `done` reports a write that already succeeded; it stays on screen even if the reload fails.
   * Resolves true when the groups were reloaded.
   */
  const load = async (done?: string): Promise<boolean> => {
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
      if (mine !== request) return false;
      // The page emptied under us (for example, the last groups were labelled): go to the last page.
      const last = clampPage(page, result.total, result.page_size);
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
      savedTerms.sync(result.source_fingerprint);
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
      // After an apply, drop only the drafts the reloaded taxonomy now holds; the form keeps them as real entries.
      // Drafts added since (for example after a failed reload) stay.
      if (done || clearDraftsOnReload) {
        clearDraftsOnReload = false;
        drafts.dropHeld(tax);
      }
      return true;
    } catch (error) {
      if (mine !== request) return false;
      if (done) {
        say(reloadFailedMessage(done), "warn");
        reload.hidden = false;
        clearDraftsOnReload = true;
        return false;
      }
      say(error instanceof ApiProblem
        ? `${error.message} Refresh from the workbook if the index is stale.`
        : "The local API could not be reached. Check that it is running.", "warn");
      return false;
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

  bindOrganizeActions({
    client, drafts, check, apply, summary, issues,
    getState: () => state,
    setState: (next) => { state = next; },
    setBusy: (on) => { busy = on; renderControls(); },
    say, showStale, clearCheckResult,
    load: (done) => load(done),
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
  return { element, load: async () => { await load(); } };
}
