import { ApiProblem, type ApiClient } from "../../api/client";
import type { components } from "../../api/types";
import { labelCells, scrollRegion } from "../../components/table_labels";
import { appStore } from "../../state/app_state";
import { confirmAction } from "../import/apply_confirmation";
import type { Tone } from "./organize_actions";

type Term = components["schemas"]["SavedTermOut"];
type Kind = Term["dimension"];

const KINDS: Record<Kind, string> = { purpose: "Purpose", flow: "Flow", merchant: "Merchant", tag: "Tag" };
const STALE = "The workbook changed, so nothing was deleted. Check the list, then try again.";
const LOST =
  "The local API could not be reached, so the term may or may not be deleted. Check that it is running, then reload the page.";

/** What the saved-terms section needs from the Organize page. */
export interface SavedTermsContext {
  client: ApiClient;
  say(text: string, tone: Tone): void;
  setBusy(busy: boolean): void;
  /** Reloads the groups. `done` reports a finished delete; resolves false when the reload failed. */
  reload(done?: string): Promise<boolean>;
}

const isUnused = (term: Term) => term.row_count === 0 && !term.has_children;

function usage(term: Term): string {
  if (term.has_children) return "Has sub-categories. Delete those first.";
  if (term.row_count === 0) return "Not used";
  return term.row_count === 1 ? "1 row" : `${term.row_count} rows`;
}

/** What the owner agrees to before a delete. */
function consequences(term: Term): string[] {
  const one = term.row_count === 1;
  const rows = one ? "1 row" : `${term.row_count} rows`;
  const loss: Record<Kind, string> = {
    purpose: `${rows} ${one ? "loses" : "lose"} this Purpose and ${one ? "goes" : "go"} back to Needs labels.`,
    flow: `${rows} ${one ? "loses this Flow and keeps its" : "lose this Flow and keep their"} other labels.`,
    tag: `${rows} ${one ? "loses this Tag and keeps its" : "lose this Tag and keep their"} other labels.`,
    merchant: `${rows} no longer ${one ? "shows" : "show"} this Merchant.`,
  };
  return [
    term.row_count === 0 ? "No rows use it." : loss[term.dimension],
    ...(term.dimension === "merchant" ? ["The Merchant's matching rules are deleted too."] : []),
    "No transaction is deleted. The workbook is backed up first, so close it in Excel.",
    "If an import review is open, apply it first. This change makes it out of date.",
  ];
}

/** Lists the workbook's saved Purposes, Flows, Merchants and Tags, and deletes one at a time. */
export function createSavedTerms(ctx: SavedTermsContext) {
  const element = document.createElement("details");
  element.className = "saved-terms";
  const title = document.createElement("summary");
  title.textContent = "Saved terms";
  const help = document.createElement("p");
  help.className = "help-text";
  help.textContent = "Delete a Purpose, Flow, Merchant or Tag you do not want, such as a typing mistake.";

  const filters = document.createElement("div");
  filters.className = "filters";
  const kindLabel = document.createElement("label");
  kindLabel.className = "filter";
  const kind = document.createElement("select");
  kind.append(...Object.entries(KINDS).map(([value, text]) => new Option(text, value)));
  kindLabel.append("Kind", kind);
  const unusedLabel = document.createElement("label");
  unusedLabel.className = "filter";
  const unused = document.createElement("input");
  unused.type = "checkbox";
  unusedLabel.append(unused, "Only unused");
  filters.append(kindLabel, unusedLabel);

  const status = document.createElement("p");
  status.className = "help-text";
  status.setAttribute("role", "status");
  const retry = document.createElement("button");
  retry.type = "button";
  retry.className = "button secondary";
  retry.textContent = "Try again";
  retry.hidden = true;

  const table = document.createElement("table");
  table.className = "ledger-table responsive";
  const caption = table.createCaption();
  caption.className = "visually-hidden"; // the heading above already says it
  caption.textContent = "Saved terms";
  const head = table.createTHead().insertRow();
  for (const name of ["Name", "Used by", "Action"]) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = name;
    head.append(th);
  }
  const body = table.createTBody();
  const region = scrollRegion(table);
  element.append(title, help, filters, status, retry, region);

  let terms: Term[] = [];
  let fingerprint: string | null = null; // the workbook version the list shows; null when it is not loaded
  let request = 0;
  let deleting = false;

  const buttons = () => [...body.querySelectorAll<HTMLButtonElement>("button")];

  const render = () => {
    const shown = terms.filter((t) => t.dimension === kind.value && (!unused.checked || isUnused(t)));
    body.replaceChildren();
    shown.forEach((term, index) => {
      const row = body.insertRow();
      row.insertCell().textContent = term.active ? term.name : `${term.name} (inactive)`;
      row.insertCell().textContent = usage(term);
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "button secondary small";
      remove.textContent = "Delete";
      remove.setAttribute("aria-label", `Delete ${term.name}`);
      remove.disabled = term.has_children;
      remove.addEventListener("click", () => void deleteTerm(term, index));
      row.insertCell().append(remove);
    });
    labelCells(table);
    region.hidden = shown.length === 0;
    if (fingerprint === null) return; // loading or failed: that message stays
    const name = KINDS[kind.value as Kind];
    const any = terms.some((t) => t.dimension === kind.value);
    status.textContent = shown.length > 0 ? "" : any ? `Every ${name} is in use.` : `No ${name}s are saved yet.`;
  };

  const refresh = async () => {
    const mine = ++request;
    if (fingerprint === null) status.textContent = "Loading saved terms…";
    try {
      const result = await ctx.client.savedTerms();
      if (mine !== request) return;
      terms = result.items;
      fingerprint = result.source_fingerprint;
      retry.hidden = true;
    } catch {
      if (mine !== request) return;
      terms = [];
      fingerprint = null;
      retry.hidden = false;
      status.textContent = "Saved terms could not be loaded. Check that the local API is running and up to date.";
    }
    render();
  };

  /** The deleted row's button is gone: go to the next one, else the one before, else Kind. */
  const focusNear = (index: number, preventScroll: boolean) => {
    const all = buttons();
    const enabled = (b: HTMLButtonElement) => !b.disabled;
    (all.slice(index).find(enabled) ?? all.slice(0, index).reverse().find(enabled) ?? kind).focus({ preventScroll });
  };

  async function deleteTerm(term: Term, index: number) {
    const source = fingerprint;
    if (deleting || source === null) return;
    const label = `the ${KINDS[term.dimension]} “${term.name}”`;
    if (!(await confirmAction({ title: `Delete ${label}?`, lines: consequences(term), confirmLabel: "Delete" }))) return;
    deleting = true;
    let failed = false;
    ctx.setBusy(true);
    ctx.say("Deleting…", "muted");
    try {
      const result = await ctx.client.deleteSavedTerm({
        confirmed: true, source_fingerprint: source, dimension: term.dimension, term_id: term.term_id,
      });
      const next = result.cache_status === "rebuild_required" ? " Refresh from the workbook to update the index." : "";
      await ctx.reload(`Deleted ${label}.${next}`);
      ctx.setBusy(true); // the reload unlocked the page, but this list is still the old one
      await refresh();
      ctx.client.status().then((s) => appStore.set({ status: s, statusError: null }), () => undefined);
      window.dispatchEvent(new CustomEvent("finance:refreshed"));
    } catch (error) {
      failed = true;
      if (error instanceof ApiProblem && error.code === "stale_change") {
        const reloaded = await ctx.reload();
        ctx.setBusy(true);
        await refresh();
        if (reloaded) ctx.say(STALE, "warn");
      } else ctx.say(error instanceof ApiProblem ? error.message : LOST, "warn");
    } finally {
      deleting = false;
      ctx.setBusy(false);
      focusNear(index, failed); // a failure keeps its message in view
    }
  }

  kind.addEventListener("change", render);
  unused.addEventListener("change", render);
  retry.addEventListener("click", async () => {
    await refresh();
    if (retry.hidden) kind.focus();
  });
  // Covers a first visit where the groups failed to load, so sync never ran.
  element.addEventListener("toggle", () => { if (element.open && fingerprint === null && !deleting) void refresh(); });
  // An import can add terms while this page stays open.
  window.addEventListener("finance:refreshed", () => { if (!deleting) void refresh(); });

  return {
    element,
    /** Reloads the list when the page has loaded another version of the workbook. */
    sync(sourceFingerprint: string) {
      if (!deleting && sourceFingerprint !== fingerprint) void refresh();
    },
  };
}
