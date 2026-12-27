import { describe, expect, test, vi } from "vitest";
import { createDraftStore, purposesHeldByOthers, validDraftName } from "../src/state/taxonomy_drafts";
import type { components } from "../src/api/types";

type Taxonomy = components["schemas"]["TaxonomyResponse"];

function tax(): Taxonomy {
  return {
    purpose_tree: [
      { label_id: "food", display_name: "Food", parent_id: null, active: true, children: [] },
      { label_id: "old", display_name: "Old", parent_id: null, active: false, children: [] },
    ],
    flow_choices: [{ id: "f1", display_name: "Out" }],
    tag_choices: [],
    merchant_choices: [],
    taxonomy_fingerprint: "fp",
  } as Taxonomy;
}

describe("draft store", () => {
  test("resolvePurposePath reuses existing levels and drafts missing ones", () => {
    const s = createDraftStore();
    const id = s.resolvePurposePath("food > Snacks", tax());
    expect(s.entries()).toHaveLength(1);
    expect(s.entries()[0]!).toMatchObject({ dimension: "purpose", display_name: "Snacks", parent_id: "food", id });
    expect(s.resolvePurposePath("Food › snacks", tax())).toBe(id);
    expect(s.entries()).toHaveLength(1);
    const deep = s.resolvePurposePath("Food > Snacks > Chips", tax());
    expect(s.entries()).toHaveLength(2);
    expect(s.entries()[1]!.parent_id).toBe(id);
    expect(deep).toBe(s.entries()[1]!.id);
  });

  test("resolvePurposePath treats / as part of a name and rejects bad parts", () => {
    const s = createDraftStore();
    expect(s.resolvePurposePath("Airtime/Data", tax())).not.toBeNull();
    expect(s.entries()).toHaveLength(1);
    expect(s.entries()[0]!.display_name).toBe("Airtime/Data");
    expect(s.resolvePurposePath("Food >  > X", tax())).toBeNull();
    expect(s.resolvePurposePath("", tax())).toBeNull();
    expect(s.resolvePurposePath("=SUM(A1)", tax())).toBeNull();
    expect(s.resolvePurposePath("Food > -x", tax())).toBeNull();
    expect(s.resolvePurposePath("x".repeat(121), tax())).toBeNull();
    expect(s.resolvePurposePath("Old", tax())).toBeNull();
    expect(s.entries()).toHaveLength(1);
  });

  test("withDrafts adds draft nodes to purpose_tree and choices without mutating", () => {
    const s = createDraftStore();
    const t = tax();
    const before = JSON.stringify(t);
    const p = s.resolvePurposePath("Food > Snacks", t)!;
    const f = s.add("flow", "In", null);
    s.add("tag", "T", null);
    s.add("merchant", "M", null);
    const out = s.withDrafts(t);
    expect(JSON.stringify(t)).toBe(before);
    expect(out.purpose_tree[0]!.children[0]).toMatchObject({ label_id: p, active: true, children: [] });
    expect(out.flow_choices.map((c) => c.id)).toContain(f.id);
    expect(out.tag_choices).toHaveLength(1);
    expect(out.merchant_choices).toHaveLength(1);
  });

  test("draft ids match the server pattern", () => {
    const s = createDraftStore();
    for (const d of ["purpose", "flow", "tag", "merchant"] as const) {
      expect(s.add(d, "x", null).id).toMatch(/^(purpose|flow|tag|merchant)-[0-9a-f]{32}$/);
    }
  });

  test("subscribe notifies on add/remove/clear and unsubscribes", () => {
    const s = createDraftStore();
    const fn = vi.fn();
    const off = s.subscribe(fn);
    const e = s.add("tag", "x", null);
    s.remove(e.id);
    s.clear();
    expect(fn).toHaveBeenCalledTimes(3);
    off();
    s.add("tag", "y", null);
    expect(fn).toHaveBeenCalledTimes(3);
  });

  test("remove cascades to descendants with one notify", () => {
    const s = createDraftStore();
    s.resolvePurposePath("Food > A > B", tax());
    const other = s.add("tag", "T", null);
    const fn = vi.fn();
    s.subscribe(fn);
    s.remove(s.entries()[0]!.id);
    expect(s.entries().map((e) => e.id)).toEqual([other.id]);
    expect(fn).toHaveBeenCalledTimes(1);
  });

  test("withDrafts drops drafts with a missing parent", () => {
    const s = createDraftStore();
    s.add("purpose", "Orphan", "purpose-" + "0".repeat(32));
    expect(s.withDrafts(tax()).purpose_tree.map((n) => n.display_name)).toEqual(["Food", "Old"]);
  });

  test("name validation and trimmed storage", () => {
    for (const bad of ["a\tb", "a\u0000b", "a\u007fb", "a\u0085b", "=x", "x".repeat(121), "  "]) {
      expect(validDraftName(bad)).toBe(false);
      expect(() => createDraftStore().add("tag", bad, null)).toThrow(RangeError);
    }
    expect(createDraftStore().add("tag", "  Ok  ", null).display_name).toBe("Ok");
  });
});

describe("draft store replace", () => {
  test("replace seeds without duplicating", () => {
    const s = createDraftStore();
    const e = { id: `flow-${"a".repeat(32)}`, dimension: "flow" as const, display_name: "X", parent_id: null };
    s.replace([e]);
    s.replace([e]);
    expect(s.entries()).toEqual([e]);
  });
});

describe("purposePathAddsUnderLeaf", () => {
  const t = (): Taxonomy => ({
    ...tax(),
    purpose_tree: [{ label_id: "h", display_name: "Household", parent_id: null, active: true, children: [
      { label_id: "rent", display_name: "Rent", parent_id: "h", active: true, children: [] },
    ] }],
  });
  const none = new Set<string>();
  test("refuses only a level under a leaf that is chosen on the page", () => {
    const s = createDraftStore();
    expect(s.purposePathAddsUnderLeaf("Household > Rent > Deposit", t(), none)).toBe(false);
    expect(s.purposePathAddsUnderLeaf("Household > Rent > Deposit", t(), new Set(["rent"]))).toBe(true);
    expect(s.purposePathAddsUnderLeaf("Household > Fares", t(), new Set(["rent"]))).toBe(false);
    expect(s.purposePathAddsUnderLeaf("Household", t(), none)).toBe(false);
    expect(s.purposePathAddsUnderLeaf("Transport", t(), none)).toBe(false);
    const transport = s.resolvePurposePath("Transport", t())!;
    expect(s.purposePathAddsUnderLeaf("Transport > Matatu", t(), new Set([transport]))).toBe(true);
    expect(s.purposePathAddsUnderLeaf("Transport > Matatu", t(), none)).toBe(false);
  });

  test("on an empty vocabulary, Food then Food > Groceries both succeed when nothing is chosen", () => {
    const empty = (): Taxonomy => ({ ...tax(), purpose_tree: [] });
    const s = createDraftStore();
    const food = s.resolvePurposePath("Food", empty())!;
    expect(s.purposePathAddsUnderLeaf("Food > Groceries", empty(), none)).toBe(false);
    const groceries = s.resolvePurposePath("Food > Groceries", empty())!;
    expect(s.entries().find((e) => e.id === groceries)!.parent_id).toBe(food);
    expect(s.entries()).toHaveLength(2);
  });
});

describe("purposesHeldByOthers", () => {
  test("drops one copy of the form's own Purpose, so another holder still counts", () => {
    expect([...purposesHeldByOthers(["food", null, "rent"], "food")]).toEqual(["rent"]);
    expect([...purposesHeldByOthers(["food", "food"], "food")]).toEqual(["food"]);
    expect([...purposesHeldByOthers(["food", "rent"], null)].sort()).toEqual(["food", "rent"]);
    expect([...purposesHeldByOthers([], "food")]).toEqual([]);
  });
});

describe("usedBy", () => {
  test("returns the used drafts with their draft parents, and leaves out the rest", () => {
    const s = createDraftStore();
    const snacks = s.add("purpose", "Snacks", null);
    const unused = s.add("flow", "tar", null);
    const chips = s.add("purpose", "Chips", snacks.id);
    const tag = s.add("tag", "Trip", null);
    expect(s.usedBy([chips.id, null, "food", tag.id]).map((e) => e.id)).toEqual([snacks.id, chips.id, tag.id]);
    expect(s.usedBy([])).toEqual([]);
    expect(s.entries().map((e) => e.id)).toContain(unused.id); // still on the page, only not sent
  });
});

describe("dropHeld", () => {
  test("removes only drafts the taxonomy now holds and keeps a pending child of an applied parent", () => {
    const s = createDraftStore();
    const snacks = s.add("purpose", "Snacks", null);
    const chips = s.add("purpose", "Chips", snacks.id);
    const flow = s.add("flow", "Gift out", null);
    const extra = s.add("tag", "Extra", null);
    const held: Taxonomy = {
      ...tax(),
      purpose_tree: [...tax().purpose_tree, { label_id: snacks.id, display_name: "Snacks", parent_id: null, active: true, children: [] }],
      flow_choices: [...tax().flow_choices, { id: flow.id, display_name: "Gift out" }],
    };
    const listener = vi.fn();
    s.subscribe(listener);
    s.dropHeld(held);
    expect(s.entries().map((e) => e.id)).toEqual([chips.id, extra.id]);
    expect(listener).toHaveBeenCalledTimes(1);
    s.dropHeld(held);
    expect(listener).toHaveBeenCalledTimes(1); // nothing changed, no notify
  });
});
