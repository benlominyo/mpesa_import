import type { ApiClient } from "../api/client";
import type { components } from "../api/types";
import type { IconName } from "./icons";

type WorkbookStatus = components["schemas"]["WorkbookStatus"];

export interface PageDef {
  id: string;
  title: string;
  group: "start" | "work" | "insight";
  icon: IconName;
  render(container: HTMLElement): void;
}

export const GROUPS: { id: PageDef["group"]; title: string | null }[] = [
  { id: "start", title: null },
  { id: "work", title: "Work" },
  { id: "insight", title: "Insight" },
];

/** Where an empty hash goes: a first run starts at the checklist. */
export function defaultRoute(status: WorkbookStatus | null): "start" | "ledger" {
  return status && status.transaction_count > 0 ? "ledger" : "start";
}

/** Groups that still need an owner decision, or null when it can't be known. */
export async function needsReviewCount(client: ApiClient): Promise<number | null> {
  try {
    const page = await client.labelGroups({ status: "needs_review", page: 1, page_size: 1 });
    return page.total;
  } catch {
    return null;
  }
}

/** A page is built once and kept, so its controls and choices survive navigation. */
export function lazyPage(
  id: string, title: string, group: PageDef["group"], icon: IconName,
  build: () => { element: HTMLElement; load(): Promise<void> },
): PageDef {
  let built: ReturnType<typeof build> | null = null;
  return {
    id, title, group, icon,
    render(container) {
      const first = built === null;
      built ??= build();
      container.replaceChildren(built.element);
      if (first) void built.load();
    },
  };
}
