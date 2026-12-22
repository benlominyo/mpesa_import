import type { components } from "../../api/types";
import { formatKes } from "../../format/money";

type Row = components["schemas"]["TransactionRow"];

const COLUMNS = ["Date", "Description", "Purpose", "Flow", "Merchant", "Tags", "Income", "Expense", "Review"] as const;
const AMOUNT_COLUMNS = new Set([6, 7]);

function cells(row: Row): string[] {
  return [
    row.date_iso,
    row.description,
    // The API joins with " > "; the forms show paths with " › ".
    // Left as a plain replace: a workbook name may itself contain " > ", and the joined string can't tell the two apart.
    row.purpose_path?.replaceAll(" > ", " › ") ?? "—",
    row.flow ?? "—",
    row.merchant ?? "—",
    row.tag_names.length ? row.tag_names.join(", ") : "—",
    formatKes(row.income_minor),
    formatKes(row.expense_minor),
    row.review_status === "owner-approved" ? "Approved" : "Pending review",
  ];
}

/** Read-only table. Rows are updated in place, never rebuilt wholesale. */
export function createLedgerTable() {
  const table = document.createElement("table");
  table.className = "ledger-table";
  const caption = table.createCaption();
  caption.textContent = "Ledger transactions";
  const headRow = table.createTHead().insertRow();
  for (const name of COLUMNS) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = name;
    if (COLUMNS.indexOf(name) === 6 || COLUMNS.indexOf(name) === 7) th.className = "amount";
    headRow.append(th);
  }
  const body = table.createTBody();

  const update = (rows: Row[], captionText: string) => {
    caption.textContent = captionText;
    rows.forEach((row, index) => {
      const tr = body.rows[index] ?? body.insertRow();
      tr.dataset.transactionId = row.transaction_id;
      tr.dataset.review = row.review_status;
      cells(row).forEach((text, col) => {
        const cell = tr.cells[col] ?? tr.insertCell();
        if (AMOUNT_COLUMNS.has(col)) cell.className = "amount";
        if (cell.textContent !== text) cell.textContent = text;
      });
    });
    while (body.rows.length > rows.length) body.deleteRow(-1);
  };
  return { element: table, update };
}
