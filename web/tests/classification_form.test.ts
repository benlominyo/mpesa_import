import { describe, expect, test } from "vitest";
import type { components } from "../src/api/types";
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

function select(form: HTMLElement, name: string) {
  return form.querySelector<HTMLSelectElement>(`select[name="${name}"]`)!;
}

describe("classification controls", () => {
  test("Purpose offers only active leaves", () => {
    expect(activePurposeLeaves(taxonomy.purpose_tree)).toEqual([
      { id: "groceries", path: "Household › Food › Groceries" },
      { id: "rent", path: "Household › Rent" },
      { id: "retired", path: "Household › Retired" },
    ]);
    const form = createClassificationForm(taxonomy, empty);
    const ids = [...select(form.element, "purpose").options].map((o) => o.value);
    expect(ids).toEqual(["", "groceries", "rent", "retired"]);
    expect(select(form.element, "purpose").options[1]!.textContent).toBe("Household › Food › Groceries");
  });

  test("choosing Flow keeps the chosen Purpose and Tags", () => {
    const changes: unknown[] = [];
    const form = createClassificationForm(taxonomy, empty, (v) => changes.push(v));
    const purpose = select(form.element, "purpose");
    purpose.value = "rent";
    purpose.dispatchEvent(new Event("change", { bubbles: true }));
    const tags = select(form.element, "tags");
    tags.options[1]!.selected = true;
    tags.dispatchEvent(new Event("change", { bubbles: true }));
    const flow = select(form.element, "flow");
    flow.value = "flow_out";
    flow.dispatchEvent(new Event("change", { bubbles: true }));
    expect(form.values()).toEqual({ purposeLeafId: "rent", flowId: "flow_out", tagIds: ["tag_b"], merchantId: null, duplicate: null });
    expect(changes).toHaveLength(3);
    expect(form.element.querySelector('select[name="purpose"]')).toBe(purpose);
  });

  test("initial values are shown, unknown ones dropped", () => {
    const form = createClassificationForm(taxonomy, { ...empty, purposeLeafId: "groceries", flowId: "gone", tagIds: ["tag_a", "gone"] });
    expect(form.values()).toEqual({ ...empty, purposeLeafId: "groceries", tagIds: ["tag_a"] });
  });

  test("buildImportDecision sends nulls for unset fields", () => {
    const decision = buildImportDecision("row-1", empty, false);
    expect(decision).toEqual({
      transaction_id: "row-1", purpose_leaf_id: null, flow_id: null, tag_ids: [], merchant_id: null,
      owner_approved: false, duplicate_decision: null,
    });
    expect(Object.keys(decision)).toHaveLength(7);
    expect(buildImportDecision("row-2", { ...empty, purposeLeafId: "rent", duplicate: "skip" }, true)).toMatchObject({
      purpose_leaf_id: "rent", owner_approved: true, duplicate_decision: "skip",
    });
  });

  test("compact help stays available to screen readers", () => {
    const form = createClassificationForm(taxonomy, empty, undefined, { compactHelp: true });
    const help = form.element.querySelector(`#${select(form.element, "purpose").getAttribute("aria-describedby")}`)!;
    expect(help.classList.contains("visually-hidden")).toBe(true);
    expect(help.textContent).toMatch(/why/i);
  });

  test("Tags field is hidden when no Tags exist", () => {
    const form = createClassificationForm({ ...taxonomy, tag_choices: [] }, empty);
    expect(select(form.element, "tags").closest<HTMLElement>(".field")!.hidden).toBe(true);
  });

  test("help text states each field's meaning", () => {
    const form = createClassificationForm(taxonomy, empty);
    const helpFor = (name: string) => {
      const control = select(form.element, name);
      const id = control.getAttribute("aria-describedby")!;
      return form.element.querySelector(`#${id}`)!.textContent!;
    };
    expect(helpFor("purpose")).toMatch(/why/i);
    expect(helpFor("flow")).toMatch(/how the money moved/i);
    expect(helpFor("merchant")).toMatch(/payee/i);
    expect(helpFor("merchant")).toMatch(/not.*purpose/i);
    expect(helpFor("tags")).toMatch(/optional/i);
    for (const name of ["purpose", "flow", "merchant", "tags"]) {
      const control = select(form.element, name);
      expect(form.element.querySelector(`label[for="${control.id}"]`)?.textContent).toBeTruthy();
    }
  });
});
