import { describe, expect, test, vi } from "vitest";
import type { ApiClient } from "../src/api/client";
import type { components } from "../src/api/types";
import { createOrganizePage } from "../src/features/organize/organize_page";

type Group = components["schemas"]["LabelGroupOut"];
type Page = components["schemas"]["LabelGroupPage"];

const taxonomy = {
  purpose_tree: [
    { label_id: "food", display_name: "Food", parent_id: null, active: true, children: [] },
    { label_id: "rent", display_name: "Rent", parent_id: null, active: true, children: [] },
  ],
  flow_choices: [], tag_choices: [], merchant_choices: [], taxonomy_fingerprint: "tf",
};

function group(key: string, ids: string[], patch: Partial<Group> = {}): Group {
  return {
    group_key: key, sample_description: `Synthetic ${key}`, transaction_ids: ids, count: ids.length,
    income_minor: 0, expense_minor: 100, first_date_iso: "2026-01-01", last_date_iso: "2026-01-02",
    status: "unlabeled", purpose_leaf_id: null, flow_id: null, merchant_id: null, tag_ids: [], mixed: false,
    suggestion: null, abstention_reason: null, bulk_labelable: true, ...patch,
  };
}

const pageOf = (items: Group[]): Page => ({
  items, page: 1, page_size: 25, total: items.length, unidentified_count: 0, source_fingerprint: "sf", taxonomy_fingerprint: "tf",
});

const flush = () => new Promise((r) => setTimeout(r, 0));

/** A fake server whose taxonomy holds whatever the last apply wrote. */
function appliedWorld() {
  let applied: { id: string; display_name: string }[] = [];
  const ledgerChanges = vi.fn(async (body: { mode: string; new_entries: { id: string; display_name: string }[] }) => {
    if (body.mode === "apply") applied = body.new_entries;
    return {
      applied: body.mode === "apply", can_apply: true, affected_transaction_count: 1, new_entry_count: 1, issues: [],
      cache_status: body.mode === "apply" ? "current" : "not_applicable",
    };
  });
  const taxonomyNow = vi.fn(async () => ({
    ...taxonomy,
    purpose_tree: [...taxonomy.purpose_tree, ...applied.map((e) => ({ label_id: e.id, display_name: e.display_name, parent_id: null, active: true, children: [] }))],
  }));
  return { ledgerChanges, taxonomy: taxonomyNow };
}

async function mount(items: Group[], extra: Partial<Record<keyof ApiClient, unknown>> = {}) {
  const client = {
    taxonomy: vi.fn(async () => taxonomy),
    labelGroups: vi.fn(async () => pageOf(items)),
    status: vi.fn(async () => ({ ready: true })),
    savedTerms: vi.fn(async () => ({ items: [], source_fingerprint: "sf" })),
    ...extra,
  } as unknown as ApiClient;
  const page = createOrganizePage(client);
  document.body.replaceChildren(page.element);
  await page.load();
  const root = page.element;
  const button = (text: string) => [...root.querySelectorAll("button")].find((b) => b.textContent === text)!;
  const box = (key: string) => root.querySelector<HTMLInputElement>(`tr[data-group-key="${key}"] input[type=checkbox]`)!;
  const purpose = root.querySelector<HTMLInputElement>('input[id$="-purpose-input"]')!;
  const choosePurpose = (text: string) => {
    purpose.value = text;
    purpose.dispatchEvent(new Event("input", { bubbles: true }));
    root.querySelector<HTMLElement>("ul[id$='-purpose-list'] li")!
      .dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
  };
  const purposeNotice = () => root.querySelector<HTMLElement>('[data-field="purpose"] [role="status"]')!.textContent;
  return { client, root, button, box, purpose, choosePurpose, purposeNotice };
}

describe("organize page", () => {
  test("the no-description group is listed with a note and a disabled checkbox", async () => {
    const { root, box } = await mount([group("plain", ["t1"]), group("blank", ["t2", "t3"], { sample_description: "", bulk_labelable: false })]);
    expect(box("plain").disabled).toBe(false);
    expect(box("blank").disabled).toBe(true);
    expect(root.querySelector('tr[data-group-key="blank"]')!.textContent).toContain(
      "These rows have no usable description, so they can't be labelled as a group.");
    expect(root.querySelector('tr[data-group-key="plain"]')!.textContent).not.toContain("no usable description");
  });

  test("rows that lost their Purpose show what they still have, and Apply says it replaces that", async () => {
    const choices = { ...taxonomy, flow_choices: [{ id: "expense", display_name: "Expense" }], tag_choices: [{ id: "weekly", display_name: "Weekly" }] };
    const { root, box } = await mount(
      [group("kept", ["t1"], { flow_id: "expense", tag_ids: ["weekly"] }), group("bare", ["t2"])],
      { taxonomy: vi.fn(async () => choices) });
    const current = (key: string) => root.querySelector<HTMLTableRowElement>(`tr[data-group-key="${key}"]`)!.cells[4]!.textContent;
    expect(current("kept")).toContain("Expense");
    expect(current("kept")).toContain("Weekly");
    expect(current("bare")).toBe("—");
    const note = [...root.querySelectorAll<HTMLElement>(".help-text")]
      .find((p) => p.textContent === "Applying replaces any Purpose, Flow and Tags already on these rows.")!;
    expect(note.hidden).toBe(true);
    // A mixed group cannot show every value, so the note does not depend on what the cell shows.
    box("bare").click();
    expect(note.hidden).toBe(false);
  });

  test("more than 5,000 selected rows disables Check and says so", async () => {
    const ids = (p: string, n: number) => Array.from({ length: n }, (_, i) => `${p}${i}`);
    const { root, box, button, choosePurpose } = await mount([group("a", ids("a", 3000)), group("b", ids("b", 2001))]);
    choosePurpose("Food");
    box("a").click();
    expect(button("Check").disabled).toBe(false);
    box("b").click();
    expect(button("Check").disabled).toBe(true);
    expect(root.textContent).toContain("Select at most 5,000 rows per change (selected: 5,001).");
    box("b").click();
    expect(root.textContent).not.toContain("Select at most 5,000");
  });

  test("a failed reload after Apply keeps the new entries", async () => {
    let reloads = 0;
    const world = appliedWorld();
    const labelGroups = vi.fn(async () => {
      if (reloads++ > 0) throw new TypeError("offline");
      return pageOf([group("a", ["t1"])]);
    });
    const { root, box, button, choosePurpose } = await mount([], { labelGroups, ...world });
    choosePurpose("Snacks");
    box("a").click();
    button("Check").click();
    await flush();
    expect(button("Apply").disabled).toBe(false);
    button("Apply").click();
    await flush();
    await flush();
    expect(root.querySelector(".load-state")!.textContent).toContain("could not be reloaded");
    expect(root.querySelector(".draft-list")!.textContent).toContain("Snacks");
  });

  test("a successful reload after Apply clears the new entries", async () => {
    const world = appliedWorld();
    const { root, box, button, choosePurpose } = await mount([group("a", ["t1"])], world);
    choosePurpose("Snacks");
    box("a").click();
    button("Check").click();
    await flush();
    button("Apply").click();
    await flush();
    await flush();
    expect((root.querySelector(".draft-list") as HTMLElement).hidden).toBe(true);
  });

  test("creating under a visible group's suggested Purpose shows the inline message", async () => {
    const suggestion = {
      purpose_leaf_id: "rent", flow_id: null, tag_ids: [], merchant_id: null, assignment_method: "model" as const,
      confidence: 0.9, rationale: "r", support_by_facet: {}, evaluation_by_facet: {}, pending: true as const,
    };
    const { choosePurpose, purposeNotice } = await mount([group("a", ["t1"], { suggestion })]);
    choosePurpose("Rent > Deposit");
    expect(purposeNotice()).toContain("already chosen");
    choosePurpose("Food > Snacks");
    expect(purposeNotice()).toBe("");
  });

  test("after Use suggestion, a level under the suggested Purpose may be created", async () => {
    const suggestion = {
      purpose_leaf_id: "rent", flow_id: null, tag_ids: [], merchant_id: null, assignment_method: "model" as const,
      confidence: 0.9, rationale: "r", support_by_facet: {}, evaluation_by_facet: {}, pending: true as const,
    };
    const { root, box, choosePurpose, purposeNotice, purpose } = await mount([group("a", ["t1"], { suggestion })]);
    root.querySelector<HTMLButtonElement>("button[aria-label='Use suggestion for Synthetic a']")!.click();
    expect(purpose.value).toBe("Rent");
    choosePurpose("Rent > Deposit");
    expect(purposeNotice()).toBe("");
    expect(purpose.value).toBe("Rent › Deposit");
    expect(root.querySelector(".draft-list")!.textContent).toContain("Deposit");
    // A selected group is being relabelled, so its suggestion does not block either.
    choosePurpose("Rent › Deposit");
    box("a").click();
    choosePurpose("Rent > Deposit > Small");
    expect(purposeNotice()).toBe("");
  });

  test("after a failed post-apply reload, the next successful reload clears the drafts", async () => {
    let calls = 0;
    const world = appliedWorld();
    const labelGroups = vi.fn(async () => {
      if (++calls === 2) throw new TypeError("offline");
      return pageOf([group("a", ["t1"])]);
    });
    const { root, box, button, choosePurpose } = await mount([], { labelGroups, ...world });
    choosePurpose("Snacks");
    box("a").click();
    button("Check").click();
    await flush();
    button("Apply").click();
    await flush();
    await flush();
    expect(root.querySelector(".draft-list")!.textContent).toContain("Snacks");
    button("Reload groups").click();
    await flush();
    await flush();
    expect((root.querySelector(".draft-list") as HTMLElement).hidden).toBe(true);
    expect(root.querySelector(".draft-list")!.textContent).toContain("New entries (0)");
  });

  test("a draft added after a failed reload survives the next successful reload", async () => {
    let calls = 0;
    const world = appliedWorld();
    const labelGroups = vi.fn(async () => {
      if (++calls === 2) throw new TypeError("offline");
      return pageOf([group("a", ["t1"])]);
    });
    const { root, box, button, choosePurpose } = await mount([], { labelGroups, ...world });
    choosePurpose("Snacks");
    box("a").click();
    button("Check").click();
    await flush();
    button("Apply").click();
    await flush();
    await flush();
    choosePurpose("Extra");
    const list = () => root.querySelector(".draft-list")!.textContent!;
    expect(list()).toContain("Snacks");
    expect(list()).toContain("Extra");
    button("Reload groups").click();
    await flush();
    await flush();
    expect(list()).not.toContain("Snacks");
    expect(list()).toContain("Extra");
    expect(list()).toContain("New entries (1)");
  });
});
