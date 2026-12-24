import { describe, expect, test, vi } from "vitest";
import type { ApiClient } from "../src/api/client";
import { createImportPage } from "../src/features/import/import_page";
import { preview, row } from "./import_fixtures";

vi.mock("../src/features/import/apply_confirmation", () => ({ confirmAction: async () => true }));

const taxonomy = {
  purpose_tree: [{ label_id: "rent", display_name: "Rent", parent_id: null, active: true, children: [] }],
  flow_choices: [], tag_choices: [], merchant_choices: [], taxonomy_fingerprint: "tf",
};
const status = { ready: true, fingerprint: "f2", taxonomy_fingerprint: "tf", transaction_count: 4, cache_status: "current" as const };
const approved = {
  transaction_id: "a", purpose_leaf_id: "rent", flow_id: null, tag_ids: [], merchant_id: null,
  owner_approved: true, duplicate_decision: null, left_out: false,
};
const flush = () => new Promise((r) => setTimeout(r, 0));

function staged() {
  return preview([row("a", { decision: approved }), row("b", { left_out: true }), row("c", { left_out: true })]);
}

function fakeClient(apply: () => Promise<unknown>) {
  return {
    taxonomy: vi.fn(async () => taxonomy),
    createPreview: vi.fn(async () => staged()),
    saveDecisions: vi.fn(async () => ({ ...staged(), can_apply: true })),
    apply: vi.fn(apply),
    status: vi.fn(async () => status),
  };
}

async function open(client: unknown) {
  const page = createImportPage(client as ApiClient);
  document.body.replaceChildren(page.element);
  const file = new File(["%PDF"], "s.pdf");
  const input = page.element.querySelector<HTMLInputElement>('input[type="file"]')!;
  Object.defineProperty(input, "files", { value: [file], configurable: true });
  page.element.querySelector("form")!.dispatchEvent(new Event("submit", { cancelable: true }));
  await flush();
  return { page: page.element, file };
}

const buttons = (root: HTMLElement) => [...root.querySelectorAll("button")];
const byText = (root: HTMLElement, text: string) => buttons(root).find((b) => b.textContent === text);
const countFor = (root: HTMLElement, term: string) =>
  [...root.querySelectorAll(".counts dt")].find((dt) => dt.textContent === term)?.nextElementSibling?.textContent;

async function saveAndApply(page: HTMLElement) {
  byText(page, "Save decisions")!.click();
  await flush();
  buttons(page).find((b) => b.textContent!.startsWith("Apply"))!.click();
  await flush();
  await flush();
}

describe("import in rounds", () => {
  test("import approved rows only leaves the rest out", async () => {
    const client = { taxonomy: vi.fn(async () => taxonomy), createPreview: vi.fn(async () => preview([row("a", { decision: approved }), row("b"), row("c")])) };
    const { page } = await open(client);
    page.querySelector<HTMLInputElement>('.import-table tr[data-transaction-id="b"] input[type="checkbox"]')!.click(); // selection is ignored
    byText(page, "Import approved rows only")!.click();

    expect(countFor(page, "Left out for later")).toBe("2");
    expect(buttons(page).some((b) => b.textContent === "Apply 1 reviewed row")).toBe(true);
  });

  test("continue is offered only after a confirmed apply with left-out rows", async () => {
    const result = (left: number) => async () => ({
      workbook_applied: true, cache_status: "current", included_count: 1, skipped_count: 0, left_out_count: left, refresh_required: false,
    });
    for (const [apply, expected] of [
      [result(2), true], [result(0), false], [async () => { throw new TypeError("lost"); }, false],
    ] as const) {
      const { page } = await open(fakeClient(apply));
      await saveAndApply(page);
      expect(Boolean(byText(page, "Continue with the 2 left-out rows"))).toBe(expected);
    }
  });

  test("continue re-sends the same file and filters to rows needing a decision", async () => {
    const client = fakeClient(async () => ({
      workbook_applied: true, cache_status: "current", included_count: 1, skipped_count: 0, left_out_count: 2, refresh_required: false,
    }));
    const { page, file } = await open(client);
    await saveAndApply(page);
    byText(page, "Continue with the 2 left-out rows")!.click();
    await flush();

    expect(client.createPreview).toHaveBeenCalledTimes(2);
    expect((client.createPreview.mock.calls[1] as unknown[])[0]).toBe(file);
    expect(page.querySelector<HTMLSelectElement>("#row-filter")!.value).toBe("unresolved");
  });
});
