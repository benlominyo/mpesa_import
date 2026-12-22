import { ApiProblem, type ApiClient } from "../../api/client";
import { appStore } from "../../state/app_state";
import type { DraftStore } from "../../state/taxonomy_drafts";
import {
  applyErrorMessage, buildLedgerChange, canApply, clearSelection, invalidateCheck, isReady, markChecked, selectionSummary, type OrganizeState,
} from "./organize_state";

export type Tone = "ok" | "warn" | "muted";

/** What the Check and Apply handlers need from the Organize page. */
export interface OrganizeActionContext {
  client: ApiClient;
  drafts: DraftStore;
  check: HTMLButtonElement;
  apply: HTMLButtonElement;
  summary: HTMLElement;
  issues: HTMLElement;
  getState(): OrganizeState | null;
  setState(state: OrganizeState): void;
  /** Sets the in-flight flag and re-renders the controls. */
  setBusy(busy: boolean): void;
  say(text: string, tone: Tone): void;
  showStale(): void;
  clearCheckResult(): void;
  /** Reloads groups after a write; resolves false when the reload failed. */
  load(done: string): Promise<boolean>;
}

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

function item(className: string, text: string) {
  const li = document.createElement("li");
  li.className = className;
  li.textContent = text;
  return li;
}

/** Wires Check (validate only) and Apply (write) for the Organize page. */
export function bindOrganizeActions(ctx: OrganizeActionContext): void {
  const { client, drafts } = ctx;

  ctx.check.addEventListener("click", async () => {
    const start = ctx.getState();
    if (!start || !isReady(start)) return;
    const pending = buildLedgerChange(start, drafts, "check");
    ctx.setBusy(true);
    ctx.clearCheckResult();
    ctx.say("Checking…", "muted");
    try {
      const result = await client.ledgerChanges(pending);
      const state = markChecked(ctx.getState() ?? start, drafts, result);
      ctx.setState(state);
      for (const issue of result.issues) {
        ctx.issues.append(item(`issue ${issue.severity}`, `${issue.severity === "error" ? "Blocking" : "Note"}: ${issue.message}`));
      }
      if (result.can_apply) {
        const groups = selectionSummary(state).groups;
        ctx.summary.textContent = `${plural(result.affected_transaction_count, "row", "rows")} in ${plural(groups, "group", "groups")} will be labelled; ${plural(result.new_entry_count, "new entry", "new entries")} will be created.`;
        ctx.say("Check passed. Review the summary, then apply.", "ok");
      } else if (result.issues.some((i) => i.code === "stale_change")) {
        ctx.showStale();
      } else {
        ctx.summary.textContent = "These changes cannot be applied yet. Fix the issues below, then check again.";
        ctx.say("Check found issues.", "warn");
      }
    } catch (error) {
      ctx.say(error instanceof ApiProblem ? error.message : "The local API could not be reached. Check that it is running.", "warn");
    } finally {
      ctx.setBusy(false);
    }
  });

  ctx.apply.addEventListener("click", async () => {
    const start = ctx.getState();
    if (!start || !canApply(start, drafts)) return;
    const pending = buildLedgerChange(start, drafts, "apply");
    ctx.setBusy(true);
    ctx.say("Applying…", "muted");
    try {
      const result = await client.ledgerChanges(pending);
      ctx.setState(clearSelection(ctx.getState() ?? start));
      ctx.clearCheckResult();
      const index = result.cache_status === "rebuild_required" ? " Refresh from the workbook to update the index." : "";
      // Reload first: the new entries now exist server-side, so clearing the drafts keeps them in the form.
      // A failed reload keeps the drafts; the message already asks the owner to reload.
      if (await ctx.load(`Labelled ${plural(result.affected_transaction_count, "row", "rows")}.${index}`)) drafts.clear();
      client.status().then((status) => appStore.set({ status, statusError: null }), () => undefined);
      window.dispatchEvent(new CustomEvent("finance:refreshed"));
    } catch (error) {
      const state = ctx.getState();
      if (state) ctx.setState(invalidateCheck(state));
      if (error instanceof ApiProblem && error.code === "stale_change") ctx.showStale();
      else ctx.say(applyErrorMessage(error), "warn");
      ctx.clearCheckResult();
    } finally {
      ctx.setBusy(false);
    }
  });
}
