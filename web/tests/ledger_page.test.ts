import { describe, expect, test, vi } from "vitest";
import type { ApiClient } from "../src/api/client";
import type { components } from "../src/api/types";
import { createLedgerPage } from "../src/features/ledger/ledger_page";

type Row = components["schemas"]["TransactionRow"];

const flush = () => new Promise((r) => setTimeout(r, 0));

function row(id: string, date: string): Row {
  return {
    transaction_id: id, period: date.slice(0, 7), date_iso: date, description: `Synthetic ${id}`,
    income_minor: null, expense_minor: 1000, purpose_path: null, flow: null, merchant: null, tag_names: [],
    review_status: "pending", assignment_method: null, exception_reason: "",
  };
}

function fakeClient(overrides: Partial<ApiClient> = {}) {
  let fingerprint = 0;
  return {
    transactions: vi.fn(async () => ({ items: [row("a", "2026-01-05"), row("b", "2026-01-06")], page: 1, page_size: 25, total: 2 })),
    status: vi.fn(async () => ({ ready: true, fingerprint: `fp${++fingerprint}`, taxonomy_fingerprint: "tf", transaction_count: 2, cache_status: "current" as const })),
    ledgerChanges: vi.fn(async () => ({ applied: false, can_apply: true, affected_transaction_count: 1, new_entry_count: 0, issues: [], cache_status: "not_applicable" as const })),
    ...overrides,
  } as unknown as ApiClient;
}

async function mount(client: ApiClient) {
  const page = createLedgerPage(client);
  document.body.replaceChildren(page.element);
  await page.load();
  return page;
}

const editButton = (name: string) =>
  [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.getAttribute("aria-label") === name)!;
const form = () => document.querySelector<HTMLFormElement>("form.ledger-edit-form");

describe("ledger page edit form", () => {
  test("each Edit reads a fresh workbook status for its fingerprint", async () => {
    const client = fakeClient();
    await mount(client);
    editButton("Edit row 1, 2026-01-05").click();
    await flush();
    form()!.querySelector<HTMLInputElement>("#ledger-edit-description")!.value = "Synthetic changed";
    form()!.dispatchEvent(new Event("input", { bubbles: true }));
    form()!.requestSubmit();
    await flush();
    const body = (client.ledgerChanges as ReturnType<typeof vi.fn>).mock.calls[0]![0];
    expect(body.source_fingerprint).toBe("fp1");
    editButton("Edit row 2, 2026-01-06").click();
    await flush();
    expect((client.status as ReturnType<typeof vi.fn>).mock.calls.length).toBe(2);
  });

  test("a workbook refresh closes an open edit, which would otherwise stay stale", async () => {
    await mount(fakeClient());
    editButton("Edit row 1, 2026-01-05").click();
    await flush();
    expect(form()).not.toBeNull();
    window.dispatchEvent(new CustomEvent("finance:refreshed"));
    await flush();
    expect(form()).toBeNull();
  });

  test("a pending apply does not close a form opened for another row", async () => {
    let finishApply: (value: unknown) => void = () => undefined;
    const ledgerChanges = vi.fn(async (body: { mode: string }) => body.mode === "apply"
      ? new Promise((resolve) => { finishApply = resolve; })
      : { applied: false, can_apply: true, affected_transaction_count: 1, new_entry_count: 0, issues: [], cache_status: "not_applicable" });
    await mount(fakeClient({ ledgerChanges } as unknown as Partial<ApiClient>));
    editButton("Edit row 1, 2026-01-05").click();
    await flush();
    form()!.querySelector<HTMLInputElement>("#ledger-edit-description")!.value = "Synthetic changed";
    form()!.dispatchEvent(new Event("input", { bubbles: true }));
    form()!.requestSubmit();
    await flush();
    [...form()!.querySelectorAll("button")].find((b) => b.textContent === "Apply")!.click();
    await flush();
    editButton("Edit row 2, 2026-01-06").click();
    await flush();
    expect(form()!.querySelector("h3")!.textContent).toContain("row 2");
    finishApply({ applied: true, can_apply: true, affected_transaction_count: 1, new_entry_count: 0, issues: [], cache_status: "current" });
    await flush();
    expect(form()?.querySelector("h3")?.textContent).toContain("row 2");
  });
});
