import { describe, expect, it } from "vitest";
import type { components } from "../src/api/types";
import { createLedgerTable } from "../src/features/ledger/ledger_table";

type Row = components["schemas"]["TransactionRow"];
const row: Row = {
  transaction_id: "t1", period: "2026-01", date_iso: "2026-01-06", description: "x".repeat(200),
  income_minor: null, expense_minor: 12550, purpose_path: "Food > Groceries", flow: null, merchant: null, tag_names: [],
  review_status: "owner-approved", assignment_method: "manual", exception_reason: "",
};

describe("ledger table", () => {
  it("labels every body cell with its column and marks amounts", () => {
    const table = createLedgerTable(() => undefined);
    table.update([row], "Ledger transactions");
    const headers = [...table.element.querySelectorAll("thead th")].map((th) => th.textContent);
    const cells = [...table.element.querySelectorAll("tbody td")];
    expect(cells.map((td) => td.getAttribute("data-label"))).toEqual(headers);
    expect(table.element.classList.contains("responsive")).toBe(true);
    const expense = cells[headers.indexOf("Expense")]!;
    expect(expense.classList.contains("amount")).toBe(true);
    expect(expense.textContent!.startsWith("−")).toBe(true);
    expect(cells[headers.indexOf("Income")]!.textContent).toBe("—");
  });

  it("shows income with a plus sign", () => {
    const table = createLedgerTable();
    table.update([{ ...row, income_minor: 100000, expense_minor: null }], "c");
    const headers = [...table.element.querySelectorAll("thead th")].map((th) => th.textContent);
    expect(table.element.querySelectorAll("tbody td")[headers.indexOf("Income")]!.textContent!.startsWith("+")).toBe(true);
  });
});

describe("ledger month headings", () => {
  it("adds a month heading row where the month changes, and removes it when gone", () => {
    const table = createLedgerTable(() => undefined);
    const at = (id: string, day: string): Row => ({ ...row, transaction_id: id, date_iso: day, period: day.slice(0, 7) });
    table.update([at("a", "2026-01-02"), at("b", "2026-01-09"), at("c", "2025-12-30")], "c");
    const headings = () => [...table.element.querySelectorAll("tbody tr.month-heading th")].map((th) => th.textContent);
    expect(headings()).toEqual(["January 2026", "December 2025"]);
    expect(table.element.querySelectorAll("tbody tr[data-transaction-id]")).toHaveLength(3);
    expect(table.element.querySelector<HTMLTableCellElement>("tr.month-heading th")!.colSpan).toBe(10);

    table.update([at("a", "2026-01-02")], "c");
    expect(headings()).toEqual(["January 2026"]);
    expect(table.element.querySelectorAll("tbody tr")).toHaveLength(2);
  });

  it("Edit opens the row now shown, after headings shift rows", () => {
    const edited: string[] = [];
    const table = createLedgerTable((r) => edited.push(r.transaction_id));
    const at = (id: string, day: string): Row => ({ ...row, transaction_id: id, date_iso: day, period: day.slice(0, 7) });
    table.update([at("a", "2026-01-02"), at("b", "2026-02-09")], "c");
    table.update([at("x", "2026-01-02"), at("y", "2026-01-03"), at("z", "2026-02-01")], "c");
    for (const button of table.element.querySelectorAll<HTMLButtonElement>("tbody button")) button.click();
    expect(edited).toEqual(["x", "y", "z"]);
  });
});

import { labelCells } from "../src/components/table_labels";

describe("labelCells", () => {
  it("copies header text onto every body cell", () => {
    const table = document.createElement("table");
    const head = table.createTHead().insertRow();
    for (const name of ["Date", "Amount"]) { const th = document.createElement("th"); th.textContent = name; head.append(th); }
    const tr = table.createTBody().insertRow();
    tr.insertCell(); tr.insertCell();
    labelCells(table);
    expect([...tr.cells].map((c) => c.dataset.label)).toEqual(["Date", "Amount"]);
  });
});

import { scrollRegion } from "../src/components/table_labels";

describe("scrollRegion", () => {
  it("wraps a table in a keyboard-scrollable region named by its caption", () => {
    const table = document.createElement("table");
    table.createCaption().textContent = "Ledger transactions";
    const region = scrollRegion(table);
    expect(region.classList.contains("table-scroll")).toBe(true);
    expect(region.getAttribute("role")).toBe("region");
    expect(region.getAttribute("aria-label")).toBe("Ledger transactions");
    expect(region.tabIndex).toBe(0);
    expect(region.firstElementChild).toBe(table);
  });
});

import { createImportTable } from "../src/features/import/import_table";
import { createDraftStore } from "../src/state/taxonomy_drafts";
import { preview, row as importRow } from "./import_fixtures";

describe("import table amounts", () => {
  it("expenses lead with a minus sign and income with a plus", () => {
    const taxonomy = { purpose_tree: [], flow_choices: [], tag_choices: [], merchant_choices: [], taxonomy_fingerprint: "t" };
    const labels = { purpose: (id: string) => id, flow: (id: string) => id, merchant: (id: string) => id, tag: (id: string) => id };
    const table = createImportTable(
      preview([importRow("a", { income_minor: null, expense_minor: 12550 }), importRow("b", { income_minor: 1000, expense_minor: null })]),
      () => taxonomy, createDraftStore(), labels as never, {} as never,
    );
    const amounts = [...table.element.querySelectorAll("td.amount")].map((td) => td.textContent!);
    expect(amounts[0]!.startsWith("−")).toBe(true);
    expect(amounts[1]!.startsWith("+")).toBe(true);
  });
});
