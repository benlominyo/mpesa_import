import type { components } from "../../api/types";

type WorkbookStatus = components["schemas"]["WorkbookStatus"];

export interface StartStep {
  id: "import" | "organize" | "analyze";
  title: string;
  detail: string;
  done: boolean;
  available: boolean;
  href: string | null;
}

/** The first-run checklist, import first, derived from the index status and the Organize backlog. */
export function startSteps(status: WorkbookStatus | null, needsReview: number | null): StartStep[] {
  const imported = (status?.transaction_count ?? 0) > 0;
  return [
    {
      id: "import", title: "Import a statement", href: "#import", available: status !== null, done: imported,
      detail: "Choose one M-Pesa PDF, review every row, then apply it to the workbook.",
    },
    {
      id: "organize", title: "Give rows categories", href: "#organize", available: imported,
      done: imported && needsReview === 0,
      detail: "Give each group of rows a Purpose, Flow, Merchant and Tags, all at once. Type a name to create a new one.",
    },
    {
      id: "analyze", title: "Read your month", href: "#analytics", available: imported, done: false,
      detail: "See a month's totals and where the money went.",
    },
  ];
}
