import { describe, expect, test } from "vitest";
import type { components } from "../src/api/types";
import { createDraftStore, purposesHeldByOthers } from "../src/state/taxonomy_drafts";
import { createClassificationForm } from "../src/features/review/classification_form";
import { activePurposeLeaves, buildImportDecision } from "../src/features/review/review_state";

type Taxonomy = components["schemas"]["TaxonomyResponse"];
type Node = components["schemas"]["TaxonomyNode"];

const node = (label_id: string, display_name: string, children: Node[] = [], active = true, parent_id: string | null = null): Node => ({
  label_id, display_name, parent_id, active, children,
});

const taxonomy: Taxonomy = {
  purpose_tree: [
    node("household", "Household", [
      node("food", "Food", [node("groceries", "Groceries", [], true, "food"), node("old_food", "Old food", [], false, "food")], true, "household"),
      node("rent", "Rent", [], true, "household"),
      node("retired", "Retired", [node("retired_child", "Retired child", [], false, "retired")], true, "household"),
    ]),
    node("inactive_root", "Inactive root", [], false),
  ],
  flow_choices: [{ id: "flow_out", display_name: "Outflow" }, { id: "flow_in", display_name: "Money in" }],
  tag_choices: [{ id: "tag_a", display_name: "Trip" }, { id: "tag_b", display_name: "Gift" }],
  merchant_choices: [{ id: "merchant_x", display_name: "Synthetic Shop" }],
  taxonomy_fingerprint: "tf",
};

const empty = { purposeLeafId: null, flowId: null, tagIds: [], merchantId: null, duplicate: null };

const input = (form: HTMLElement, name: string) => form.querySelector<HTMLInputElement>(`input[id$="-${name}-input"]`)!;
const type = (form: HTMLElement, name: string, text: string) => {
  const i = input(form, name);
  i.value = text;
  i.dispatchEvent(new Event("input", { bubbles: true }));
};
const options = (form: HTMLElement, name: string) =>
  [...form.querySelectorAll(`ul[id$="-${name}-input-list"] li, ul[id$="-${name}-list"] li`)].map((li) => li.textContent);
const choose = (form: HTMLElement, name: string, text: string) => {
  type(form, name, text);
  const li = [...form.querySelectorAll<HTMLElement>(`ul[id$="-${name}-list"] li`)].find((l) => l.textContent === text || l.textContent!.startsWith("Create"))!;
  li.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
};

describe("classification controls", () => {
  test("Purpose offers only active leaves", () => {
    expect(activePurposeLeaves(taxonomy.purpose_tree)).toEqual([
      { id: "groceries", path: "Household › Food › Groceries" },
      { id: "rent", path: "Household › Rent" },
      { id: "retired", path: "Household › Retired" },
    ]);
    const form = createClassificationForm(() => taxonomy, empty);
    type(form.element, "purpose", "");
    expect(options(form.element, "purpose")).toEqual(["Household › Food › Groceries", "Household › Rent", "Household › Retired"]);
  });

  test("choosing Flow keeps the chosen Purpose and Tags", () => {
    const changes: unknown[] = [];
    const form = createClassificationForm(() => taxonomy, empty, (v) => changes.push(v));
    choose(form.element, "purpose", "Household › Rent");
    choose(form.element, "tags", "Gift");
    choose(form.element, "flow", "Outflow");
    expect(form.values()).toEqual({ purposeLeafId: "rent", flowId: "flow_out", tagIds: ["tag_b"], merchantId: null, duplicate: null });
    expect(changes).toHaveLength(3);
    expect(input(form.element, "purpose").value).toBe("Household › Rent");
  });

  test("initial values are shown, unknown ones dropped", () => {
    const form = createClassificationForm(() => taxonomy, { ...empty, purposeLeafId: "groceries", flowId: "gone", tagIds: ["tag_a", "gone"] });
    expect(form.values()).toEqual({ ...empty, purposeLeafId: "groceries", tagIds: ["tag_a"] });
  });

  test("buildImportDecision sends nulls for unset fields", () => {
    const decision = buildImportDecision("row-1", empty, false);
    expect(decision).toEqual({
      transaction_id: "row-1", purpose_leaf_id: null, flow_id: null, tag_ids: [], merchant_id: null,
      owner_approved: false, duplicate_decision: null, left_out: false,
    });
    expect(Object.keys(decision)).toHaveLength(8);
    expect(buildImportDecision("row-2", { ...empty, purposeLeafId: "rent", duplicate: "skip" }, true)).toMatchObject({
      purpose_leaf_id: "rent", owner_approved: true, duplicate_decision: "skip",
    });
  });

  test("help text states each field's meaning and every field is labelled", () => {
    const form = createClassificationForm(() => taxonomy, empty);
    const helpFor = (name: string) => form.element.querySelector(`#${input(form.element, name).getAttribute("aria-describedby")}`)!.textContent!;
    expect(helpFor("purpose")).toMatch(/Why the money moved/);
    expect(helpFor("purpose")).toContain("use > for a sub-category");
    expect(helpFor("flow")).toMatch(/how the money moved/i);
    expect(helpFor("merchant")).toMatch(/payee/i);
    expect(helpFor("merchant")).toContain("Type a new name to add it.");
    expect(helpFor("tags")).toMatch(/optional/i);
    for (const name of ["purpose", "flow", "merchant", "tags"]) {
      expect(form.element.querySelector(`label[for="${input(form.element, name).id}"]`)?.textContent).toBeTruthy();
    }
  });

  test("Tags field is hidden when no Tags exist and nothing can be created", () => {
    const form = createClassificationForm(() => ({ ...taxonomy, tag_choices: [] }), empty);
    expect(input(form.element, "tags").closest<HTMLElement>(".field")!.hidden).toBe(true);
  });

  test("without drafts there is no Create row", () => {
    const form = createClassificationForm(() => taxonomy, empty);
    type(form.element, "purpose", "Brand new");
    expect(options(form.element, "purpose")).toEqual([]);
  });

  test("a Purpose created in one form appears in another sharing the store", () => {
    const drafts = createDraftStore();
    const a = createClassificationForm(() => taxonomy, empty, undefined, { drafts });
    const b = createClassificationForm(() => taxonomy, empty, undefined, { drafts });
    document.body.append(a.element, b.element);
    choose(a.element, "purpose", "Household > Fares");
    const id = a.values().purposeLeafId!;
    expect(id).toMatch(/^purpose-[0-9a-f]{32}$/);
    expect(drafts.entries()).toHaveLength(1);
    type(b.element, "purpose", "Fares");
    expect(options(b.element, "purpose")[0]).toBe("Household › Fares");
    b.setValues({ ...empty, purposeLeafId: id });
    expect(b.values().purposeLeafId).toBe(id);
    expect(input(b.element, "purpose").value).toBe("Household › Fares");
    b.setValues({ ...empty, purposeLeafId: "purpose-" + "0".repeat(32) });
    expect(b.values().purposeLeafId).toBeNull();
  });

  test("Flow, Merchant and Tag drafts are created and invalid names refused", () => {
    const drafts = createDraftStore();
    const f = createClassificationForm(() => taxonomy, empty, undefined, { drafts });
    choose(f.element, "flow", "Gift out");
    choose(f.element, "merchant", "New Shop");
    choose(f.element, "tags", "Safari");
    choose(f.element, "tags", "=bad");
    expect(drafts.entries().map((e) => e.dimension)).toEqual(["flow", "merchant", "tag"]);
    const v = f.values();
    expect(v.flowId).toMatch(/^flow-/);
    expect(v.merchantId).toMatch(/^merchant-/);
    expect(v.tagIds).toHaveLength(1);
  });

  test("Create on an existing parent is refused with a message", () => {
    const drafts = createDraftStore();
    const f = createClassificationForm(() => taxonomy, empty, undefined, { drafts });
    document.body.replaceChildren(f.element);
    const notice = () => f.element.querySelector<HTMLElement>('[data-field="purpose"] [role="status"]')!;
    choose(f.element, "purpose", "Household");
    expect(f.values().purposeLeafId).toBeNull();
    expect(input(f.element, "purpose").value).toBe("");
    expect(notice().textContent).toContain("no sub-categories");
    choose(f.element, "purpose", "Household › Rent");
    expect(f.values().purposeLeafId).toBe("rent");
    expect(notice().textContent).toBe("");
  });

  test("a level under a leaf is refused only while that leaf is chosen on the page", () => {
    const drafts = createDraftStore();
    let inUse = new Set<string>(["rent"]);
    const f = createClassificationForm(() => taxonomy, empty, undefined, { drafts, purposeInUse: () => inUse });
    const notice = () => f.element.querySelector<HTMLElement>('[data-field="purpose"] [role="status"]')!;
    choose(f.element, "purpose", "Household > Rent > Deposit");
    expect(f.values().purposeLeafId).toBeNull();
    expect(drafts.entries()).toHaveLength(0);
    expect(notice().textContent).toBe(
      "That category is already chosen for a transaction. Choose a different category, or add the new one at the top level.");
    inUse = new Set();
    choose(f.element, "purpose", "Household > Rent > Deposit");
    expect(f.values().purposeLeafId).toMatch(/^purpose-/);
    expect(drafts.entries()).toHaveLength(1);
  });

  test("on an empty vocabulary, Food then Food > Groceries works; with Food chosen it is refused", () => {
    const bare: Taxonomy = { ...taxonomy, purpose_tree: [] };
    const drafts = createDraftStore();
    const chosen = new Set<string>();
    const row = createClassificationForm(() => bare, empty, (v) => { chosen.clear(); if (v.purposeLeafId) chosen.add(v.purposeLeafId); },
      { drafts, purposeInUse: () => chosen });
    const other = createClassificationForm(() => bare, empty, undefined, { drafts, purposeInUse: () => chosen });
    choose(row.element, "purpose", "Food");
    const food = row.values().purposeLeafId!;
    expect(food).toMatch(/^purpose-/);
    choose(other.element, "purpose", "Food > Groceries");
    expect(other.values().purposeLeafId).toBeNull();
    chosen.clear();
    choose(other.element, "purpose", "Food > Groceries");
    expect(drafts.entries().find((e) => e.id === other.values().purposeLeafId)!.parent_id).toBe(food);
  });

  test("an invalid name shows the name message, cleared by the next pick", () => {
    const drafts = createDraftStore();
    const f = createClassificationForm(() => taxonomy, empty, undefined, { drafts });
    choose(f.element, "flow", "=bad");
    const notice = f.element.querySelector<HTMLElement>('[data-field="flow"] [role="status"]')!;
    expect(notice.textContent).toBe("Names must be 1–120 characters and cannot start with =, +, - or @.");
    choose(f.element, "flow", "Outflow");
    expect(notice.textContent).toBe("");
  });
});

describe("Purpose create rules", () => {
  const bare: Taxonomy = { ...taxonomy, purpose_tree: [node("food", "Food")] };

  test("a row may add a level under its own Purpose and moves to the new leaf", () => {
    const drafts = createDraftStore();
    const held: (string | null)[] = ["food"]; // only this row holds Food
    const f = createClassificationForm(() => bare, { ...empty, purposeLeafId: "food" }, (v) => { held[0] = v.purposeLeafId; },
      { drafts, purposeInUse: (own) => purposesHeldByOthers(held, own) });
    choose(f.element, "purpose", "Food > Groceries");
    const leaf = f.values().purposeLeafId!;
    expect(leaf).toMatch(/^purpose-/);
    expect(drafts.entries()).toEqual([expect.objectContaining({ id: leaf, display_name: "Groceries", parent_id: "food" })]);
  });

  test("it is still refused when another row also holds that Purpose", () => {
    const drafts = createDraftStore();
    const held: (string | null)[] = ["food", "food"];
    const f = createClassificationForm(() => bare, { ...empty, purposeLeafId: "food" }, undefined,
      { drafts, purposeInUse: (own) => purposesHeldByOthers(held, own) });
    choose(f.element, "purpose", "Food > Groceries");
    expect(f.values().purposeLeafId).toBe("food");
    expect(drafts.entries()).toHaveLength(0);
    expect(f.element.querySelector('[data-field="purpose"] [role="status"]')!.textContent).toContain("already chosen");
  });

  test("typing an existing leaf's own name offers that leaf, not Create; a different path still offers Create", () => {
    const drafts = createDraftStore();
    const f = createClassificationForm(() => taxonomy, empty, undefined, { drafts });
    type(f.element, "purpose", " groceries ");
    expect(options(f.element, "purpose")).toEqual(["Household › Food › Groceries"]);
    type(f.element, "purpose", "Snacks > Groceries");
    expect(options(f.element, "purpose")).toEqual(["Create “Snacks > Groceries”"]);
  });
});
