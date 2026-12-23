import type { components } from "../../api/types";
import { createStatusChip } from "../../components/status_chip";
import { formatSignedKes } from "../../format/money";

type Row = components["schemas"]["TransactionRow"];

const COLUMNS = ["Date", "Description", "Purpose", "Flow", "Merchant", "Tags", "Income", "Expense", "Review", "Actions"] as const;
const ACTION_COLUMN = 9;

/** The accessible name of a row's Edit button; it never includes the description. */
export function rowLabel(index: number, row: Row): string {
  return `row ${index + 1}, ${row.date_iso}`;
}
const AMOUNT_COLUMNS = new Set([6, 7]);
const REVIEW_COLUMN = 8;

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
    formatSignedKes(row.income_minor, null),
    formatSignedKes(null, row.expense_minor),
    row.review_status === "owner-approved" ? "Approved" : "Pending review",
  ];
}

/** Rows are updated in place, never rebuilt wholesale. Each row has an Edit button when onEdit is given. */
export function createLedgerTable(onEdit?: (row: Row, index: number) => void) {
  let current: Row[] = [];
  const table = document.createElement("table");
  table.className = "ledger-table responsive";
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
    current = rows;
    caption.textContent = captionText;
    rows.forEach((row, index) => {
      const tr = body.rows[index] ?? body.insertRow();
      tr.dataset.transactionId = row.transaction_id;
      tr.dataset.review = row.review_status;
      cells(row).forEach((text, col) => {
        const cell = tr.cells[col] ?? tr.insertCell();
        cell.dataset.label = COLUMNS[col]!;
        if (AMOUNT_COLUMNS.has(col)) cell.className = "amount";
        if (col === REVIEW_COLUMN) {
          const kind = row.review_status === "owner-approved" ? "approved" : "pending";
          if (cell.dataset.kind !== kind) {
            cell.dataset.kind = kind;
            cell.replaceChildren(createStatusChip(kind, text));
          }
        } else if (cell.textContent !== text) cell.textContent = text;
      });
      const actionCell = tr.cells[ACTION_COLUMN] ?? tr.insertCell();
      actionCell.dataset.label = COLUMNS[ACTION_COLUMN]!;
      actionCell.className = "actions-cell";
      if (onEdit) {
        let button = actionCell.querySelector("button");
        if (!button) {
          button = document.createElement("button");
          button.type = "button";
          button.className = "button secondary";
          button.textContent = "Edit";
          // Reads the row at click time, so in-place updates never leave a stale handler.
          button.addEventListener("click", () => {
            const target = current[index];
            if (target) onEdit(target, index);
          });
          actionCell.append(button);
        }
        button.setAttribute("aria-label", `Edit ${rowLabel(index, row)}`);
      }
    });
    while (body.rows.length > rows.length) body.deleteRow(-1);
  };
  return { element: table, update };
}
