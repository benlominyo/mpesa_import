import { describe, expect, test, vi } from "vitest";
import { createImportPage } from "../src/features/import/import_page";
import type { ApiClient } from "../src/api/client";
import { preview, row } from "./import_fixtures";

const taxonomy = {
  purpose_tree: [{ label_id: "rent", display_name: "Rent", parent_id: null, active: true, children: [] }],
  flow_choices: [], tag_choices: [], merchant_choices: [], taxonomy_fingerprint: "tf",
};

const flush = () => new Promise((r) => setTimeout(r, 0));

describe("import page", () => {
  test("row controls are locked while decisions are being saved", async () => {
    let release!: (value: unknown) => void;
    const client = {
      taxonomy: vi.fn(async () => taxonomy),
      createPreview: vi.fn(async () => preview([row("a")])),
      saveDecisions: vi.fn(() => new Promise((r) => { release = r; })),
    } as unknown as ApiClient;
    const page = createImportPage(client);
    document.body.replaceChildren(page.element);

    const input = page.element.querySelector<HTMLInputElement>('input[type="file"]')!;
    Object.defineProperty(input, "files", { value: [new File(["%PDF"], "s.pdf")], configurable: true });
    page.element.querySelector("form")!.dispatchEvent(new Event("submit", { cancelable: true }));
    await flush();

    const purpose = page.element.querySelector<HTMLInputElement>('.import-table input[id$="-purpose-input"]')!;
    purpose.value = "Rent";
    purpose.dispatchEvent(new Event("input", { bubbles: true }));
    page.element.querySelector<HTMLElement>(".import-table ul[id$='-purpose-list'] li")!.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
    const save = [...page.element.querySelectorAll("button")].find((b) => b.textContent === "Save decisions")!;
    save.click();
    await flush();

    expect(purpose.closest("fieldset")!.disabled).toBe(true);
    expect(page.element.querySelector<HTMLInputElement>('.import-table input[type="checkbox"]')!.disabled).toBe(true);

    release(preview([row("a")], { can_apply: false }));
    await flush();
    expect(purpose.closest("fieldset")!.disabled).toBe(false);
    expect(purpose.value).toMatch(/Rent$/);
  });

  test("a draft added or removed after saving turns Apply off until decisions are saved again", async () => {
    let release!: (value: unknown) => void;
    const client = {
      taxonomy: vi.fn(async () => taxonomy),
      createPreview: vi.fn(async () => preview([row("a")])),
      saveDecisions: vi.fn(() => new Promise((r) => { release = r; })),
    } as unknown as ApiClient;
    const page = createImportPage(client);
    document.body.replaceChildren(page.element);
    const input = page.element.querySelector<HTMLInputElement>('input[type="file"]')!;
    Object.defineProperty(input, "files", { value: [new File(["%PDF"], "s.pdf")], configurable: true });
    page.element.querySelector("form")!.dispatchEvent(new Event("submit", { cancelable: true }));
    await flush();

    const createFlow = (text: string) => {
      const flow = page.element.querySelector<HTMLInputElement>('.batch input[id$="-flow-input"]')!;
      flow.value = text;
      flow.dispatchEvent(new Event("input", { bubbles: true }));
      [...page.element.querySelectorAll<HTMLElement>(".batch ul[id$='-flow-list'] li")].find((l) => l.textContent!.startsWith("Create"))!
        .dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
    };
    const buttons = () => [...page.element.querySelectorAll("button")];
    const save = buttons().find((b) => b.textContent === "Save decisions")!;
    const apply = () => buttons().find((b) => b.textContent!.startsWith("Apply"))!;
    const remove = () => page.element.querySelector<HTMLButtonElement>(".draft-list button")!;

    createFlow("Gift out");
    save.click();
    await flush();
    expect(remove().disabled).toBe(true);
    release(preview([row("a")], { can_apply: true }));
    await flush();
    expect(apply().disabled).toBe(false);
    expect(remove().disabled).toBe(false);

    remove().click();
    expect(apply().disabled).toBe(true);

    save.click();
    release(preview([row("a")], { can_apply: true }));
    await flush();
    expect(apply().disabled).toBe(false);
    createFlow("Transfer");
    expect(apply().disabled).toBe(true);
  });

  test("a row may add a level under its own Purpose, but not while the batch form holds it", async () => {
    const client = {
      taxonomy: vi.fn(async () => taxonomy),
      createPreview: vi.fn(async () => preview([row("a")])),
    } as unknown as ApiClient;
    const page = createImportPage(client);
    document.body.replaceChildren(page.element);
    const input = page.element.querySelector<HTMLInputElement>('input[type="file"]')!;
    Object.defineProperty(input, "files", { value: [new File(["%PDF"], "s.pdf")], configurable: true });
    page.element.querySelector("form")!.dispatchEvent(new Event("submit", { cancelable: true }));
    await flush();

    const pick = (scope: string, text: string) => {
      const field = page.element.querySelector<HTMLInputElement>(`${scope} input[id$="-purpose-input"]`)!;
      field.value = text;
      field.dispatchEvent(new Event("input", { bubbles: true }));
      page.element.querySelector<HTMLElement>(`${scope} ul[id$='-purpose-list'] li`)!
        .dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
      return field;
    };
    const rowNotice = () => page.element.querySelector<HTMLElement>('.import-table [data-field="purpose"] [role="status"]')!;

    const rowField = pick(".import-table", "Rent");
    pick(".import-table", "Rent > Deposit");
    expect(rowField.value).toBe("Rent › Deposit");
    expect(rowNotice().textContent).toBe("");

    // The batch form now holds Deposit too, so the row may not add a level under it.
    pick(".batch", "Rent › Deposit");
    pick(".import-table", "Rent > Deposit > Small");
    expect(rowNotice().textContent).toContain("already chosen");
    expect(rowField.value).toBe("Rent › Deposit");
  });

  test("Leave out for now marks the row left out and locks its form", async () => {
    const client = {
      taxonomy: vi.fn(async () => taxonomy),
      createPreview: vi.fn(async () => preview([row("a"), row("b")])),
    } as unknown as ApiClient;
    const page = createImportPage(client);
    document.body.replaceChildren(page.element);
    const input = page.element.querySelector<HTMLInputElement>('input[type="file"]')!;
    Object.defineProperty(input, "files", { value: [new File(["%PDF"], "s.pdf")], configurable: true });
    page.element.querySelector("form")!.dispatchEvent(new Event("submit", { cancelable: true }));
    await flush();

    const tr = page.element.querySelector<HTMLTableRowElement>('.import-table tr[data-transaction-id="a"]')!;
    const leave = [...tr.querySelectorAll("label")].find((l) => l.textContent!.includes("Leave out for now"))!.querySelector("input")!;
    leave.click();

    expect(tr.classList.contains("left-out")).toBe(true);
    expect(tr.querySelector(".row-state")!.textContent).toBe("Left out: not imported this time. Continue brings it back.");
    expect(tr.querySelector<HTMLFieldSetElement>("fieldset")!.disabled).toBe(true);
  });

  test.each([["an existing Flow", "Expense", false], ["a Flow created earlier", "Savings move", true]])(
    "creating a Flow on one row keeps %s on an approved row", async (_name, flowText, create) => {
      const client = {
        taxonomy: vi.fn(async () => ({ ...taxonomy, flow_choices: [{ id: "flow-0123456789abcdef0123456789abcdef", display_name: "Expense" }] })),
        createPreview: vi.fn(async () => preview([row("a"), row("b")])),
        saveDecisions: vi.fn(async (_id: string, body: { decisions: unknown[]; new_entries: never[] }) =>
          preview([row("a", { decision: body.decisions[0] as never }), row("b", { decision: body.decisions[1] as never })], { new_entries: body.new_entries })),
      } as unknown as ApiClient;
      const page = createImportPage(client);
      document.body.replaceChildren(page.element);
      const input = page.element.querySelector<HTMLInputElement>('input[type="file"]')!;
      Object.defineProperty(input, "files", { value: [new File(["%PDF"], "s.pdf")], configurable: true });
      page.element.querySelector("form")!.dispatchEvent(new Event("submit", { cancelable: true }));
      await flush();

      const rowScope = (id: string) => `.import-table tr[data-transaction-id="${id}"]`;
      const choose = (id: string, field: string, text: string, createNew: boolean) => {
        const box = page.element.querySelector<HTMLInputElement>(`${rowScope(id)} input[id$="-${field}-input"]`)!;
        box.value = text;
        box.dispatchEvent(new Event("input", { bubbles: true }));
        const items = [...page.element.querySelectorAll<HTMLElement>(`${rowScope(id)} ul[id$='-${field}-list'] li`)];
        const item = createNew ? items.find((li) => li.textContent!.startsWith("Create"))! : items[0]!;
        item.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
        return box;
      };
      choose("a", "purpose", "Rent", false);
      const flowA = choose("a", "flow", flowText, create);
      page.element.querySelector<HTMLInputElement>(`${rowScope("a")} .approve input`)!.click();
      expect(flowA.value).toBe(flowText);
      [...page.element.querySelectorAll("button")].find((b) => b.textContent === "Save decisions")!.click();
      await flush();

      choose("b", "flow", "Brand new flow", true);

      expect(flowA.value).toBe(flowText);
      expect(page.element.querySelector(`${rowScope("a")} .row-state`)!.textContent).toBe("Approved.");
    });
});


describe("blocking rows panel on the import page", () => {
  const load = async (blockers: unknown[], canApply: boolean) => {
    const client = {
      taxonomy: vi.fn(async () => taxonomy),
      createPreview: vi.fn(async () => preview([row("a")])),
      saveDecisions: vi.fn(async () => preview([row("a")], { can_apply: canApply, blockers } as never)),
    } as unknown as ApiClient;
    const page = createImportPage(client);
    document.body.replaceChildren(page.element);
    const input = page.element.querySelector<HTMLInputElement>('input[type="file"]')!;
    Object.defineProperty(input, "files", { value: [new File(["%PDF"], "s.pdf")], configurable: true });
    page.element.querySelector("form")!.dispatchEvent(new Event("submit", { cancelable: true }));
    await flush();
    return page;
  };
  const save = (page: { element: HTMLElement }) => [...page.element.querySelectorAll("button")].find((b) => b.textContent === "Save decisions")!;

  test("appears after Save decisions when Apply stays off", async () => {
    const page = await load([{ transaction_id: "a", code: "not_approved", message: "Approve a Purpose for this row, or leave it out." }], false);
    expect(page.element.querySelector(".blocking-panel")).toBeNull();
    save(page).click();
    await flush();
    expect(page.element.querySelector(".blocking-panel")!.textContent).toContain("Approve a Purpose");
  });

  test("is absent when Apply is allowed", async () => {
    const page = await load([], true);
    save(page).click();
    await flush();
    expect(page.element.querySelector(".blocking-panel")).toBeNull();
  });
});
