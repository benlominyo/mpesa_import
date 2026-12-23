import type { components } from "../../api/types";

type WorkbookStatus = components["schemas"]["WorkbookStatus"];

export interface StartStep {
  id: "load" | "import" | "organize" | "analyze";
  title: string;
  detail: string;
  done: boolean;
  available: boolean;
  href: string | null;
}

/** The first-run checklist, derived from the index status and the Organize backlog. */
export function startSteps(status: WorkbookStatus | null, needsReview: number | null): StartStep[] {
  const loaded = status?.cache_status === "current";
  const hasRows = (status?.transaction_count ?? 0) > 0;
  const imported = loaded && hasRows;
  return [
    {
      id: "load", title: "Load your workbook", href: null, available: true, done: loaded,
      detail: "Read the workbook into the app's index. Do this again after editing the workbook in Excel.",
    },
    {
      id: "import", title: "Import a statement", href: "#import", available: loaded, done: imported,
      detail: "Choose one M-Pesa PDF, review every row, then apply it to the workbook.",
    },
    {
      id: "organize", title: "Give rows meaning", href: "#organize", available: imported,
      done: imported && needsReview === 0,
      detail: "Label rows that share a description with a Purpose, Flow, Merchant and Tags, all at once.",
    },
    {
      id: "analyze", title: "Read your month", href: "#analytics", available: imported, done: false,
      detail: "See a month's totals and where the money went.",
    },
  ];
}
