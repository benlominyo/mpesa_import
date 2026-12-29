import { ApiProblem, apiClient, type ApiClient } from "../../api/client";
import { scrollRegion } from "../../components/table_labels";
import { createPageHeader } from "../../components/page_header";
import type { components } from "../../api/types";
import { monthHeading } from "../../format/month";
import { helpDisclosure } from "../../components/help_disclosure";
import { appStore } from "../../state/app_state";
import { createClassificationForm } from "../review/classification_form";
import { activePurposeLeaves } from "../review/review_state";
import { createDraftList } from "../../components/draft_list";
import { confirmAction } from "./apply_confirmation";
import { renderBlockingPanel } from "./blocking_panel";
import { batchSummary, filterRows, groupBySuggestion, monthCounts, reviewCounts, suggestionValues, type RowFilter } from "./bulk_review";
import { describeValues, createImportTable, type Labels } from "./import_table";
import {
  applyAllowed, applyBatch, createImportState, draftsChanged, importOnlyApproved, includeAll, NOTHING_TO_IMPORT, pruneDrafts, purposesInUse, runApply, selectRows, setDuplicate, setLeftOut, setRow, stageDecisions,
  type ImportReviewState,
} from "./import_state";

type Taxonomy = components["schemas"]["TaxonomyResponse"];

const FILTERS: [RowFilter, string][] = [
  ["all", "All rows to review"], ["unresolved", "Needs a decision"], ["suggested", "Has a suggestion"],
  ["abstained", "No suggestion"], ["duplicate", "Possible duplicates"], ["conflict", "Differs from suggestion"],
  ["ledger", "Already in the ledger"],
];

// Built on each call so labels include drafts made after the preview loaded.
export function labelsFor(taxonomy: () => Taxonomy): Labels {
  const name = (pick: (t: Taxonomy) => { id: string; display_name: string }[], id: string) =>
    pick(taxonomy()).find((c) => c.id === id)?.display_name ?? id;
  return {
    purpose: (id) => (id ? activePurposeLeaves(taxonomy().purpose_tree).find((l) => l.id === id)?.path ?? id : "not chosen"),
    flow: (id) => (id ? name((t) => t.flow_choices, id) : "none"),
    merchant: (id) => (id ? name((t) => t.merchant_choices, id) : "none"),
    tag: (id) => name((t) => t.tag_choices, id),
  };
}

/** "Flow: Gift" or "Purpose: Household › Food", walking draft parents up through the tree. */
export function describeEntry(tax: Taxonomy, entries: { id: string; dimension: string; display_name: string; parent_id: string | null }[]) {
  const names = new Map<string, { name: string; parent: string | null }>();
  const walk = (nodes: Taxonomy["purpose_tree"]) => nodes.forEach((n) => {
    names.set(n.label_id, { name: n.display_name, parent: n.parent_id });
    walk(n.children);
  });
  walk(tax.purpose_tree);
  for (const e of entries) names.set(e.id, { name: e.display_name, parent: e.parent_id });
  return (e: { id: string; dimension: string }) => {
    const path: string[] = [];
    for (let id: string | null = e.id; id && names.has(id) && path.length < 20; id = names.get(id)!.parent) path.unshift(names.get(id)!.name);
    return `${e.dimension[0]!.toUpperCase()}${e.dimension.slice(1)}: ${path.join(" › ")}`;
  };
}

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

function filterField(id: string, text: string) {
  const wrap = el("div", "filter");
  const label = el("label", undefined, text);
  const select = el("select");
  select.id = id;
  label.htmlFor = id;
  wrap.append(label, select);
  return { wrap, select };
}

function formatSize(bytes: number) {
  return bytes < 1024 * 1024 ? `${(bytes / 1024).toFixed(1)} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export function createImportPage(client: ApiClient = apiClient) {
  const element = el("section", "import-page");
  element.setAttribute("aria-labelledby", "import-heading");
  const heading = createPageHeader({ id: "import-heading", title: "Import", lede: "Bring in one M-Pesa statement. Review every row before it is added." });

  // Upload
  const upload = el("form", "upload-form");
  const fileLabel = el("label", undefined, "M-Pesa statement (PDF)");
  const file = el("input");
  file.type = "file";
  file.id = "statement-file";
  file.accept = "application/pdf,.pdf";
  file.required = true;
  fileLabel.htmlFor = file.id;
  const submit = el("button", "button", "Create preview");
  submit.type = "submit";
  const uploadHelp = helpDisclosure("statement upload",
    "The PDF is sent only to the local API on this computer to build a preview. Nothing is written to the workbook until you apply.", file);
  const fileInfo = el("p", "file-info");
  upload.append(fileLabel, file, submit, uploadHelp.button, uploadHelp.panel, fileInfo);

  const message = el("p", "load-state");
  message.setAttribute("role", "status");
  message.setAttribute("aria-live", "polite");
  const review = el("div", "review-area");
  element.append(heading, upload, message, review);

  let taxonomy: Taxonomy | null = null;
  let state: ImportReviewState | null = null;
  let filter: RowFilter = "all";
  let month: string | null = null;
  let render: (() => void) | null = null;
  let unsubscribeDrafts: (() => void) | null = null;
  // shortcut: the File is kept in memory (never storage) so Continue can re-preview it; cleared on the next upload.
  let statement: File | null = null;

  const say = (text: string, tone: "ok" | "warn" | "muted") => {
    message.textContent = text;
    message.dataset.tone = tone;
  };

  const showReview = (initial: ImportReviewState, tax: Taxonomy, startFilter: RowFilter = "all", startMonth: string | null = null) => {
    state = initial;
    filter = startFilter;
    month = startMonth;
    const drafts = initial.drafts;
    const withDrafts = () => drafts.withDrafts(tax);
    const labels = labelsFor(withDrafts);

    const issues = el("ul", "issues");
    for (const issue of initial.preview.issues) {
      if (issue.code === "duplicate_review_required") continue;
      issues.append(el("li", `issue ${issue.severity}`, `${issue.severity === "error" ? "Blocking" : "Note"}: ${issue.message}`));
    }

    // Summary and actions
    const summary = el("section", "summary");
    summary.setAttribute("aria-labelledby", "summary-heading");
    const summaryHeading = el("h3", undefined, "Review summary");
    summaryHeading.id = "summary-heading";
    const counts = el("dl", "counts");
    const stage = button("Save decisions");
    const apply = button("Apply reviewed rows");
    const applyNote = el("p", "help-text");
    const continueRound = button("Continue");
    continueRound.hidden = true;
    const blocking = el("div");
    summary.append(summaryHeading, counts, stage, apply, applyNote, blocking, continueRound);

    // Batch tools
    const batch = el("section", "batch");
    batch.setAttribute("aria-labelledby", "batch-heading");
    const batchHeading = el("h3", undefined, "Decide several rows at once");
    batchHeading.id = "batch-heading";
    const groups = el("ul", "groups");
    // Rebuilt on every render: a row leaves its group once approved, left out or skipped, and groups follow the chosen month.
    const renderGroups = (review: ImportReviewState) => {
      groups.replaceChildren();
      const scope = month ? ` in ${monthHeading(month)}` : "";
      for (const group of groupBySuggestion(review, month)) {
        const li = el("li");
        const text = `${group.ids.length} ${group.ids.length === 1 ? "row" : "rows"}${scope} with the same suggestion: ${describeValues(labels, group.values)}`;
        const pick = button("Select these rows", true);
        pick.addEventListener("click", () => update((s) => selectRows(selectRows(s, s.selected, false), group.ids, true)));
        const accept = button("Accept this suggestion for these rows", true);
        accept.disabled = !group.values.purposeLeafId;
        accept.addEventListener("click", async () => {
          if (!state) return;
          const ok = await confirmAction({
            title: `Approve the suggestion for ${group.ids.length} ${group.ids.length === 1 ? "row" : "rows"}${scope}?`,
            lines: [describeValues(labels, group.values), "This approves the values on each row. Nothing is written until you apply."],
            confirmLabel: `Approve ${group.ids.length} ${group.ids.length === 1 ? "row" : "rows"}`,
          });
          if (ok) update((s) => {
            const next = applyBatch(selectRows(selectRows(s, s.selected, false), group.ids, true), suggestionValues(
              s.preview.rows.find((r) => r.transaction_id === group.ids[0])!.suggestion!,
            ));
            return selectRows(next, next.selected, false);
          });
        });
        li.append(text, " ", pick, " ", accept);
        groups.append(li);
      }
    };
    const inUse = (own: string | null): ReadonlySet<string> => (state ? purposesInUse(state, [batchForm.values().purposeLeafId], own) : new Set());
    const batchForm = createClassificationForm(() => tax, { purposeLeafId: null, flowId: null, tagIds: [], merchantId: null, duplicate: null }, undefined, { drafts, purposeInUse: inUse });
    const selectedCount = el("p", "selected-count");
    const selectShown = button("Select all shown rows", true);
    const clearSelection = button("Clear selection", true);
    const setBatch = button("Set these values on selected rows");
    const onlySelected = button("Import approved rows only", true);
    const includeEvery = button("Include all rows", true);
    batch.append(batchHeading, groups, selectedCount, selectShown, clearSelection, onlySelected, includeEvery, batchForm.element, setBatch);

    // Filters
    const { wrap: showWrap, select: filterSelect } = filterField("row-filter", "Show");
    const inLedger = filterRows(initial, "ledger").length;
    for (const [value, text] of FILTERS) filterSelect.append(new Option(value === "ledger" ? `${text} (${inLedger})` : text, value));
    const { wrap: monthWrap, select: monthSelect } = filterField("month-filter", "Month");
    monthSelect.append(new Option("All months", ""), ...monthCounts(initial).map((m) => new Option(monthHeading(m.month), m.month)));
    const filters = el("div", "filters");
    filters.append(showWrap, monthWrap);

    const table = createImportTable(initial.preview, () => tax, drafts, labels, {
      onSelect: (id, selected) => update((s) => selectRows(s, [id], selected), false),
      onValues: (id, values, approved) => update((s) => setRow(s, id, values, approved)),
      onDuplicate: (id, choice) => update((s) => setDuplicate(s, id, choice)),
      onLeaveOut: (id, leftOut) => update((s) => setLeftOut(s, [id], leftOut)),
      onUseSuggestion: (id) => update((s) => {
        const row = s.preview.rows.find((r) => r.transaction_id === id)!;
        return setRow(s, id, suggestionValues(row.suggestion!), true);
      }),
      purposeInUse: inUse,
    });

    const draftList = createDraftList(drafts, (e) => describeEntry(tax, drafts.entries())(e));
    review.replaceChildren(issues, draftList.element, summary, batch, filters, scrollRegion(table.element));
    unsubscribeDrafts?.();
    // A removed draft must leave every form and the saved choices, so its ID is never sent.
    // Any add or remove also voids the staged copy, so a new Save decisions is required.
    unsubscribeDrafts = drafts.subscribe(() => {
      if (!state || state.drafts !== drafts) return;
      batchForm.setValues(batchForm.values());
      const next = draftsChanged(pruneDrafts(state));
      if (next !== state) update(() => next);
    });

    render = () => {
      if (!state) return;
      const c = reviewCounts(state);
      counts.replaceChildren();
      for (const [term, value] of [
        ["Rows to import", c.included], ["Skipped duplicates", c.skipped], ["Left out for later", c.leftOut], ["Still need a decision", c.unresolved],
        ["Accepted rule suggestions", c.rule], ["Accepted model suggestions", c.model], ["Chosen by you", c.manual],
      ] as const) counts.append(el("dt", undefined, term), el("dd", undefined, String(value)));
      const locked = !(state.phase === "editing" || state.phase === "staged");
      stage.disabled = locked;
      apply.disabled = !applyAllowed(state);
      apply.textContent = `Apply ${c.included} reviewed ${c.included === 1 ? "row" : "rows"}`;
      applyNote.textContent = state.phase === "editing"
        ? "Save decisions first. The server then checks that every row is ready."
        : state.phase === "staged" && !state.canApply
          ? c.included === 0 ? NOTHING_TO_IMPORT : state.preview.blockers.length > 0 ? "" : "Apply stays off until every included row has an approved Purpose and every duplicate has Import or Skip. Leave out rows you want to do later."
          : "";
      const rowsById = new Map(state.preview.rows.map((r) => [r.transaction_id, r]));
      blocking.replaceChildren(...(state.phase === "staged" && !state.canApply && state.preview.blockers.length > 0
        ? [renderBlockingPanel(state.preview.blockers, (id) => {
            const r = rowsById.get(id);
            return r ? `${r.date_iso} ${r.description}` : id;
          }, (id) => {
            const r = rowsById.get(id);
            if (!r) return;
            filter = "all";
            month = r.date_iso.slice(0, 7);
            render?.();
            [...table.element.tBodies[0]!.rows].find((tr) => tr.dataset.transactionId === id)?.scrollIntoView?.({ block: "center" });
          })]
        : []));
      const left = state.phase === "applied" ? state.leftOutAfterApply : 0;
      continueRound.hidden = left === 0;
      continueRound.textContent = `Continue with the ${left} left-out ${left === 1 ? "row" : "rows"}`;
      selectedCount.textContent = `${state.selected.size} selected`;
      setBatch.disabled = locked || state.selected.size === 0;
      selectShown.disabled = clearSelection.disabled = onlySelected.disabled = includeEvery.disabled = locked;
      batchForm.element.disabled = locked;
      draftList.setDisabled(locked);
      filterSelect.value = filter;
      // Only the text changes, so an open menu stays put. Option 0 is All months.
      monthCounts(state).forEach((m, i) => {
        monthSelect.options[i + 1]!.text = `${monthHeading(m.month)} · ${m.left ? `${m.left} left` : "done"}`;
      });
      monthSelect.value = month ?? "";
      table.sync(state, filter, month);
      renderGroups(state);
      if (state.message) say(state.message, state.phase === "applied" || state.phase === "staged" ? "ok" : "warn");
    };

    filterSelect.addEventListener("change", () => {
      filter = filterSelect.value as RowFilter;
      render?.();
    });
    monthSelect.addEventListener("change", () => {
      month = monthSelect.value || null;
      render?.();
    });
    selectShown.addEventListener("click", () => update((s) => selectRows(s,
      [...table.element.tBodies[0]!.rows].filter((tr) => !tr.hidden).map((tr) => tr.dataset.transactionId!), true), false));
    clearSelection.addEventListener("click", () => update((s) => selectRows(s, s.selected, false), false));
    onlySelected.addEventListener("click", () => update(importOnlyApproved));
    includeEvery.addEventListener("click", () => update(includeAll));
    continueRound.addEventListener("click", () => {
      if (statement) void loadPreview(statement, true);
    });
    setBatch.addEventListener("click", async () => {
      if (!state) return;
      const values = batchForm.values();
      const plan = batchSummary(state, values);
      if (!values.purposeLeafId) {
        say("Choose a Purpose in the batch form before setting values on selected rows.", "warn");
        return;
      }
      if (plan.count === 0 && plan.lockedCount > 0) {
        say("All selected rows are approved. Untick I approve this classification on a row to change it.", "warn");
        return;
      }
      const ok = await confirmAction({
        title: `Set and approve these values on ${plan.count} ${plan.count === 1 ? "row" : "rows"}?`,
        lines: [
          describeValues(labels, values), "Skipped duplicates stay skipped. Nothing is written until you apply.",
          ...(plan.lockedCount > 0 ? ["Approved rows are locked. Untick I approve this classification to change one."] : []),
        ],
        confirmLabel: `Set on ${plan.count} ${plan.count === 1 ? "row" : "rows"}`,
      });
      if (ok) update((s) => {
        const next = applyBatch(s, values);
        return selectRows(next, next.selected, false);
      });
    });
    stage.addEventListener("click", async () => {
      if (!state) return;
      // Lock every control while saving, so no edit is made and then lost
      // when the server's answer replaces the state.
      const pending = state;
      state = { ...state, phase: "saving", message: null };
      render?.();
      say("Saving decisions…", "muted");
      state = await stageDecisions(pending, client);
      render?.();
    });
    apply.addEventListener("click", async () => {
      if (!state || !applyAllowed(state)) return;
      const c = reviewCounts(state);
      const ok = await confirmAction({
        title: "Write these rows to the workbook?",
        lines: [
          `${c.included} ${c.included === 1 ? "row" : "rows"} will be added to the workbook.`,
          `${c.skipped} skipped ${c.skipped === 1 ? "duplicate is" : "duplicates are"} left out.`,
          ...(c.leftOut > 0 ? [`${c.leftOut} left out for later.`] : []),
          "A backup is taken first. Close the workbook in Excel before you apply.",
        ],
        confirmLabel: "Apply to workbook",
      });
      if (!ok || !state || !applyAllowed(state)) return;
      const pending = state;
      state = { ...state, phase: "applying", message: null };
      render?.();
      say("Applying…", "muted");
      state = await runApply(pending, client, (status) => appStore.set({ status, statusError: null }));
      render?.();
      if (state.phase === "applied" || state.phase === "unknown_result") {
        window.dispatchEvent(new CustomEvent("finance:refreshed"));
      }
    });
    render();
  };

  const update = (change: (s: ImportReviewState) => ImportReviewState, clearMessage = true) => {
    if (!state) return;
    try {
      state = change(state);
      if (clearMessage && state.message === null) say("Unsaved changes. Save decisions before applying.", "muted");
    } catch (error) {
      say(error instanceof Error ? error.message : "That change was not allowed.", "warn");
    }
    render?.();
  };

  /** Builds a preview; a continued round re-trains suggestions on the rows just applied and shows what still needs a decision. */
  const loadPreview = async (chosen: File, continuing: boolean) => {
    submit.disabled = true;
    say("Reading the statement…", "muted");
    try {
      taxonomy = await client.taxonomy();
      const preview = await client.createPreview(chosen);
      const next = createImportState(preview);
      // Continue stays on the chosen month until nothing is left in it.
      const keepMonth = continuing && monthCounts(next).some((m) => m.month === month && m.left > 0);
      showReview(next, taxonomy, continuing ? "unresolved" : "all", keepMonth ? month : null);
      if (continuing) {
        const n = reviewCounts(next).unresolved;
        say(`Preview ready: ${n} ${n === 1 ? "row needs" : "rows need"} a decision. Rows already in the ledger are set to Skip.`, "ok");
      } else {
        const inLedger = filterRows(next, "ledger").length;
        const n = preview.rows.length - inLedger;
        say(`Preview ready: ${n} ${n === 1 ? "row" : "rows"} to review.${inLedger ? ` ${inLedger} already in the ledger.` : ""}`, "ok");
      }
    } catch (error) {
      say(error instanceof ApiProblem ? error.message : "The local API could not be reached.", "warn");
    } finally {
      submit.disabled = false;
    }
  };

  upload.addEventListener("submit", async (event) => {
    event.preventDefault();
    const chosen = file.files?.[0];
    if (!chosen) return;
    statement = chosen;
    fileInfo.textContent = `${chosen.name} · ${formatSize(chosen.size)}`;
    upload.reset();
    await loadPreview(chosen, false);
  });

  return { element, load: async () => {} };
}
