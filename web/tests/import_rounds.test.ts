import { describe, expect, test, vi } from "vitest";
import type { ApiClient } from "../src/api/client";
import { confirmAction } from "../src/features/import/apply_confirmation";
import { createImportPage } from "../src/features/import/import_page";
import { preview, row, suggestion } from "./import_fixtures";

vi.mock("../src/features/import/apply_confirmation", () => ({ confirmAction: vi.fn(async () => true) }));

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
const inLedger = { duplicate_candidate: true, duplicate_evidence: ["receipt"] };
const shownRows = (root: HTMLElement) => root.querySelectorAll(".import-table tbody tr:not([hidden])").length;
function choose(root: HTMLElement, selector: string, value: string) {
  const select = root.querySelector<HTMLSelectElement>(selector)!;
  select.value = value;
  select.dispatchEvent(new Event("change"));
}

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

  test("a batch clears the selection", async () => {
    const client = { taxonomy: vi.fn(async () => taxonomy), createPreview: vi.fn(async () => preview([row("a"), row("b")])) };
    const { page } = await open(client);
    for (const id of ["a", "b"]) page.querySelector<HTMLInputElement>(`.import-table tr[data-transaction-id="${id}"] input[type="checkbox"]`)!.click();
    const purpose = page.querySelector<HTMLInputElement>('.batch input[id$="-purpose-input"]')!;
    purpose.value = "Rent";
    purpose.dispatchEvent(new Event("input", { bubbles: true }));
    page.querySelector<HTMLElement>(".batch ul[id$='-purpose-list'] li")!.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
    byText(page, "Set these values on selected rows")!.click();
    await flush();

    expect(page.querySelector(".selected-count")!.textContent).toBe("0 selected");
    expect([...page.querySelectorAll<HTMLInputElement>('.import-table input[aria-label^="Select"]')].every((c) => !c.checked)).toBe(true);
  });

  test("accepting a suggestion leaves an approved row as it is", async () => {
    const suggested = { suggestion: suggestion({ purpose_leaf_id: "rent", merchant_id: null }) };
    const client = {
      taxonomy: vi.fn(async () => ({ ...taxonomy, flow_choices: [{ id: "flow_expense", display_name: "Expense" }] })),
      createPreview: vi.fn(async () => preview([row("a", { ...suggested, decision: { ...approved, flow_id: "flow_expense" } }), row("b", suggested)])),
    };
    const { page } = await open(client);
    expect(page.querySelector(".groups li")!.textContent).toContain("1 row with the same suggestion");
    byText(page, "Accept this suggestion for these rows")!.click();
    await flush();

    expect(page.querySelector<HTMLInputElement>('.import-table tr[data-transaction-id="a"] input[id$="-flow-input"]')!.value).toBe("Expense");
    expect(page.querySelector(".groups li")).toBeNull(); // b is approved now, so no undecided row is left in a group
  });

  async function approveRent(page: HTMLElement, id: string) {
    const tr = `.import-table tr[data-transaction-id="${id}"]`;
    const purpose = page.querySelector<HTMLInputElement>(`${tr} input[id$="-purpose-input"]`)!;
    purpose.value = "Rent";
    purpose.dispatchEvent(new Event("input", { bubbles: true }));
    page.querySelector<HTMLElement>(`${tr} ul[id$='-purpose-list'] li`)!.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
    page.querySelector<HTMLInputElement>(`${tr} .approve input`)!.click();
    return page.querySelector<HTMLTableRowElement>(tr)!;
  }

  test("an approved row's form is locked until unapproved", async () => {
    const client = { taxonomy: vi.fn(async () => taxonomy), createPreview: vi.fn(async () => preview([row("a")])) };
    const { page } = await open(client);
    const tr = await approveRent(page, "a");
    const form = tr.querySelector<HTMLFieldSetElement>("fieldset.classification-form")!;
    const approve = tr.querySelector<HTMLInputElement>(".approve input")!;
    expect(form.disabled).toBe(true);
    expect(approve.disabled).toBe(false);
    approve.click();
    expect(form.disabled).toBe(false);
  });

  test("a batch on only approved rows changes nothing and says so", async () => {
    const client = { taxonomy: vi.fn(async () => taxonomy), createPreview: vi.fn(async () => preview([row("a")])) };
    const { page } = await open(client);
    const tr = await approveRent(page, "a");
    tr.querySelector<HTMLInputElement>('input[aria-label^="Select"]')!.click();
    const purpose = page.querySelector<HTMLInputElement>('.batch input[id$="-purpose-input"]')!;
    purpose.value = "Rent";
    purpose.dispatchEvent(new Event("input", { bubbles: true }));
    page.querySelector<HTMLElement>(".batch ul[id$='-purpose-list'] li")!.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
    byText(page, "Set these values on selected rows")!.click();
    await flush();

    expect(page.querySelector(".load-state")!.textContent).toBe("All selected rows are approved. Untick I approve this classification on a row to change it.");
    expect(tr.querySelector(".row-state")!.textContent).toBe("Approved.");
  });

  test("Use this suggestion is off on approved and left-out rows", async () => {
    const suggested = { suggestion: suggestion({ purpose_leaf_id: "rent", merchant_id: null }) };
    const client = {
      taxonomy: vi.fn(async () => taxonomy),
      createPreview: vi.fn(async () => preview([row("a", { ...suggested, decision: approved }), row("b", { ...suggested, left_out: true }), row("c", suggested)])),
    };
    const { page } = await open(client);
    const use = (id: string) => [...page.querySelectorAll<HTMLButtonElement>(`.import-table tr[data-transaction-id="${id}"] button`)]
      .find((b) => b.textContent === "Use this suggestion")!;
    expect([use("a").disabled, use("b").disabled, use("c").disabled]).toEqual([true, true, false]);
  });

  test("a statement that is all in the ledger says so and lists the rows on request", async () => {
    const client = { taxonomy: vi.fn(async () => taxonomy), createPreview: vi.fn(async () => preview([row("a", inLedger), row("b", inLedger)])) };
    const { page } = await open(client);
    expect(page.querySelector(".load-state")!.textContent).toBe("Preview ready: 0 rows to review. 2 already in the ledger.");
    expect(shownRows(page)).toBe(0);
    expect([...page.querySelector<HTMLSelectElement>("#row-filter")!.options].at(-1)!.text).toBe("Already in the ledger (2)");
    choose(page, "#row-filter", "ledger");
    expect(shownRows(page)).toBe(2);
    expect(page.querySelector(".import-table caption")!.textContent).toBe("Statement rows: showing 2 of 2 · 2 already in the ledger");
  });

  test("Month narrows the table, and its counts follow the decisions", async () => {
    const march = { date_iso: "2026-03-05" };
    const client = { taxonomy: vi.fn(async () => taxonomy), createPreview: vi.fn(async () => preview([row("b", march), row("c", march), row("a")])) };
    const { page } = await open(client);
    const months = () => [...page.querySelector<HTMLSelectElement>("#month-filter")!.options].map((o) => o.text);
    expect(months()).toEqual(["All months", "January 2026 · 1 left", "March 2026 · 2 left"]);
    choose(page, "#month-filter", "2026-03");
    expect(shownRows(page)).toBe(2);
    byText(page, "Select all shown rows")!.click();
    expect(page.querySelector(".selected-count")!.textContent).toBe("2 selected");
    await approveRent(page, "a");
    expect(months()[1]).toBe("January 2026 · done");
    expect(page.querySelector<HTMLSelectElement>("#month-filter")!.value).toBe("2026-03");
  });

  test.each([["2026-03", "2026-03"], ["2026-01", ""]])('Continue from %s opens on month "%s"', async (chosen, expected) => {
    const march = { date_iso: "2026-03-05" };
    const client = fakeClient(async () => ({
      workbook_applied: true, cache_status: "current", included_count: 1, skipped_count: 0, left_out_count: 1, refresh_required: false,
    }));
    const first = preview([row("a", { decision: approved }), row("b", { ...march, left_out: true })]);
    client.createPreview.mockResolvedValueOnce(first).mockResolvedValueOnce(preview([row("a", inLedger), row("b", march)]));
    client.saveDecisions.mockResolvedValue({ ...first, can_apply: true });
    const { page } = await open(client);
    choose(page, "#month-filter", chosen);
    await saveAndApply(page);
    byText(page, "Continue with the 1 left-out row")!.click();
    await flush();
    expect(page.querySelector<HTMLSelectElement>("#month-filter")!.value).toBe(expected);
  });

  test("accepting a suggestion with a month chosen approves only that month", async () => {
    const suggested = { suggestion: suggestion({ purpose_leaf_id: "rent", merchant_id: null }) };
    const client = {
      taxonomy: vi.fn(async () => taxonomy),
      createPreview: vi.fn(async () => preview([row("a", suggested), row("b", { ...suggested, date_iso: "2026-03-05" })])),
    };
    const { page } = await open(client);
    choose(page, "#month-filter", "2026-03");
    expect(page.querySelector(".groups li")!.textContent).toContain("1 row in March 2026 with the same suggestion");
    byText(page, "Accept this suggestion for these rows")!.click();
    await flush();
    expect(confirmAction).toHaveBeenLastCalledWith(expect.objectContaining({ title: "Approve the suggestion for 1 row in March 2026?" }));
    const rowState = (id: string) => page.querySelector(`.import-table tr[data-transaction-id="${id}"] .row-state`)!.textContent;
    expect([rowState("a"), rowState("b")]).toEqual(["Needs a decision.", "Approved."]);
    choose(page, "#month-filter", "");
    expect(page.querySelector(".groups li")!.textContent).toContain("1 row with the same suggestion");
  });

  test("saving a statement with nothing to import says so instead of asking for decisions", async () => {
    const client = {
      taxonomy: vi.fn(async () => taxonomy),
      createPreview: vi.fn(async () => preview([row("a", inLedger), row("b", inLedger)])),
      saveDecisions: vi.fn(async () => preview([row("a", inLedger), row("b", inLedger)], { can_apply: false })),
    };
    const { page } = await open(client);
    byText(page, "Save decisions")!.click();
    await flush();
    expect(page.querySelector(".load-state")!.textContent).toBe("Decisions staged. Nothing to import: every row is skipped or left out.");
    expect(page.querySelector(".summary .help-text")!.textContent).toBe("Nothing to import: every row is skipped or left out.");
  });
});
