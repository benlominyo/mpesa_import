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
});
