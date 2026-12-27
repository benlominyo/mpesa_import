import { afterEach, beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import { ApiProblem, type ApiClient } from "../src/api/client";
import type { components } from "../src/api/types";
import { createOrganizePage } from "../src/features/organize/organize_page";

type Term = components["schemas"]["SavedTermOut"];

beforeAll(() => {
  // jsdom has no modal dialogs.
  HTMLDialogElement.prototype.showModal = function showModal() { this.open = true; };
  HTMLDialogElement.prototype.close = function close() { this.open = false; };
});

const term = (dimension: Term["dimension"], term_id: string, name: string, patch: Partial<Term> = {}): Term =>
  ({ term_id, dimension, name, active: true, row_count: 0, has_children: false, ...patch });

const TERMS: Term[] = [
  term("purpose", "food", "Food", { has_children: true }),
  term("purpose", "groceries", "Food › Groceries", { row_count: 212 }),
  term("purpose", "old", "Food › Old", { active: false }),
  term("flow", "expense", "Expense", { row_count: 1 }),
  term("flow", "tar", "tar"),
  term("flow", "tarr", "tarr"),
  term("merchant", "safa", "safa", { row_count: 3 }),
];

const flush = async () => { for (let i = 0; i < 4; i += 1) await new Promise((r) => setTimeout(r, 0)); };

/** A fake workbook: a delete removes the term and changes the fingerprint. */
function world(terms: Term[] = TERMS) {
  const now = { terms: [...terms], version: 1 };
  const client = {
    taxonomy: vi.fn(async () => ({
      purpose_tree: [], tag_choices: [], merchant_choices: [], taxonomy_fingerprint: `tf${now.version}`,
      flow_choices: now.terms.filter((t) => t.dimension === "flow").map((t) => ({ id: t.term_id, display_name: t.name })),
    })),
    labelGroups: vi.fn(async () => ({
      items: [], page: 1, page_size: 25, total: 0, unidentified_count: 0,
      source_fingerprint: `sf${now.version}`, taxonomy_fingerprint: `tf${now.version}`,
    })),
    status: vi.fn(async () => ({ ready: true })),
    savedTerms: vi.fn(async () => ({ items: [...now.terms], source_fingerprint: `sf${now.version}` })),
    deleteSavedTerm: vi.fn(async (body: { term_id: string }) => {
      now.terms = now.terms.filter((t) => t.term_id !== body.term_id);
      now.version += 1;
      return { cache_status: "current" };
    }),
  };
  return { now, client };
}

async function mount(w = world()) {
  const page = createOrganizePage(w.client as unknown as ApiClient);
  document.body.replaceChildren(page.element);
  await page.load();
  await flush();
  const box = page.element.querySelector<HTMLDetailsElement>("details.saved-terms")!;
  const kind = box.querySelector("select")!;
  const choose = (value: Term["dimension"]) => {
    kind.value = value;
    kind.dispatchEvent(new Event("change"));
  };
  return {
    ...w, box, kind, choose,
    unused: box.querySelector<HTMLInputElement>("input[type=checkbox]")!,
    rows: () => [...box.querySelectorAll<HTMLTableRowElement>("tbody tr")].map((tr) => [tr.cells[0]!.textContent, tr.cells[1]!.textContent]),
    status: () => box.querySelector("[role=status]")!.textContent,
    message: () => page.element.querySelector<HTMLElement>(".load-state")!,
    del: (name: string) => box.querySelector<HTMLButtonElement>(`button[aria-label="Delete ${name}"]`)!,
    dialog: () => document.querySelector("dialog"),
    answer: async (text: string) => {
      [...document.querySelectorAll<HTMLButtonElement>("dialog button")].find((b) => b.textContent === text)!.click();
      await flush();
    },
  };
}

beforeEach(() => document.body.replaceChildren());
afterEach(() => vi.restoreAllMocks());

describe("saved terms list", () => {
  test("shows one kind at a time with its use, and marks retired terms", async () => {
    const p = await mount();
    expect(p.rows()).toEqual([
      ["Food", "Has sub-categories. Delete those first."],
      ["Food › Groceries", "212 rows"],
      ["Food › Old (inactive)", "Not used"],
    ]);
    expect(p.del("Food").disabled).toBe(true);
    expect(p.del("Food › Old").disabled).toBe(false);
    p.choose("flow");
    expect(p.rows()).toEqual([["Expense", "1 row"], ["tar", "Not used"], ["tarr", "Not used"]]);
  });

  test("Only unused hides used terms and Purposes with sub-categories", async () => {
    const p = await mount();
    p.unused.click();
    expect(p.rows()).toEqual([["Food › Old (inactive)", "Not used"]]);
    p.choose("merchant");
    expect(p.rows()).toEqual([]);
    expect(p.status()).toBe("Every Merchant is in use.");
    p.unused.click();
    p.choose("tag");
    expect(p.status()).toBe("No Tags are saved yet.");
  });

  test("says it is loading, then offers another try after a failure", async () => {
    const w = world();
    let fail = (_: Error) => {};
    w.client.savedTerms.mockImplementationOnce(() => new Promise((_, reject) => { fail = reject; }));
    const p = await mount(w);
    expect(p.status()).toBe("Loading saved terms…");
    fail(new TypeError("offline"));
    await flush();
    expect(p.status()).toBe("Saved terms could not be loaded. Check that the local API is running and up to date.");
    const again = [...p.box.querySelectorAll("button")].find((b) => b.textContent === "Try again")!;
    expect(again.hidden).toBe(false);
    again.click();
    await flush();
    expect(again.hidden).toBe(true);
    expect(p.rows()).toHaveLength(3);
  });

  test("terms saved elsewhere appear without a page reload", async () => {
    const p = await mount();
    p.choose("tag");
    p.now.terms.push(term("tag", "new", "Weekly", { row_count: 2 }));
    window.dispatchEvent(new CustomEvent("finance:refreshed"));
    await flush();
    expect(p.rows()).toEqual([["Weekly", "2 rows"]]);
  });
});

describe("deleting a saved term", () => {
  test("Cancel deletes nothing", async () => {
    const p = await mount();
    p.choose("flow");
    p.del("tar").click();
    expect(p.dialog()!.querySelector("h2")!.textContent).toBe("Delete the Flow “tar”?");
    await p.answer("Cancel");
    expect(p.dialog()).toBeNull();
    expect(p.client.deleteSavedTerm).not.toHaveBeenCalled();
  });

  test("an unused term goes, the page says so, and focus moves to the next Delete", async () => {
    const p = await mount();
    const refreshed = vi.fn();
    window.addEventListener("finance:refreshed", refreshed, { once: true });
    p.choose("flow");
    p.del("tar").click();
    expect(p.dialog()!.textContent).toContain("No rows use it.");
    await p.answer("Delete");
    expect(p.client.deleteSavedTerm).toHaveBeenCalledWith({ confirmed: true, source_fingerprint: "sf1", dimension: "flow", term_id: "tar" });
    expect(p.rows().map(([name]) => name)).toEqual(["Expense", "tarr"]);
    expect(p.message().textContent).toBe("Deleted the Flow “tar”.");
    expect(document.activeElement).toBe(p.del("tarr"));
    expect(refreshed).toHaveBeenCalledOnce();
    // The next delete uses the new workbook version.
    p.del("tarr").click();
    await p.answer("Delete");
    expect(p.client.deleteSavedTerm).toHaveBeenLastCalledWith(expect.objectContaining({ source_fingerprint: "sf2", term_id: "tarr" }));
  });

  test("focus goes to Kind when no term is left to delete", async () => {
    const p = await mount(world([term("tag", "only", "Only")]));
    p.choose("tag");
    p.del("Only").click();
    await p.answer("Delete");
    expect(document.activeElement).toBe(p.kind);
  });

  test("the question says what a used term's rows lose", async () => {
    const p = await mount();
    const question = async (kind: Term["dimension"], name: string) => {
      p.choose(kind);
      p.del(name).click();
      const lines = [...p.dialog()!.querySelectorAll("li")].map((li) => li.textContent);
      await p.answer("Cancel");
      return lines;
    };
    const shared = [
      "No transaction is deleted. The workbook is backed up first, so close it in Excel.",
      "If an import review is open, apply it first. This change makes it out of date.",
    ];
    expect(await question("purpose", "Food › Groceries")).toEqual(
      ["212 rows lose this Purpose and go back to Needs labels.", ...shared]);
    expect(await question("flow", "Expense")).toEqual(["1 row loses this Flow and keeps its other labels.", ...shared]);
    expect(await question("merchant", "safa")).toEqual(
      ["3 rows no longer show this Merchant.", "The Merchant's matching rules are deleted too.", ...shared]);
  });

  test("a changed workbook deletes nothing, reloads the list and says so", async () => {
    const w = world();
    const p = await mount(w);
    p.choose("flow");
    w.now.version = 5;
    w.client.deleteSavedTerm.mockRejectedValueOnce(new ApiProblem(409, "stale_change", "x"));
    p.del("tar").click();
    await p.answer("Delete");
    expect(p.message().textContent).toBe("The workbook changed, so nothing was deleted. Check the list, then try again.");
    expect(p.message().dataset.tone).toBe("warn");
    p.del("tar").click();
    await p.answer("Delete");
    expect(p.client.deleteSavedTerm).toHaveBeenLastCalledWith(expect.objectContaining({ source_fingerprint: "sf5" }));
  });

  test("a refusal shows the server's reason, in view, and keeps the term", async () => {
    const scrolled = vi.fn();
    Element.prototype.scrollIntoView = function scrollIntoView() { scrolled(this); };
    const w = world();
    const p = await mount(w);
    p.choose("flow");
    w.client.deleteSavedTerm.mockRejectedValueOnce(new ApiProblem(409, "workbook_locked", "Close it, then try again."));
    p.del("tar").click();
    await p.answer("Delete");
    expect(p.message().textContent).toBe("Close it, then try again.");
    expect(scrolled).toHaveBeenCalledWith(p.message()); // a long list can push the message off screen
    expect(p.del("tar").matches(":disabled")).toBe(false);
    expect(document.activeElement).toBe(p.del("tar"));
  });

  test("a lost connection does not claim that nothing happened", async () => {
    const w = world();
    const p = await mount(w);
    p.choose("flow");
    w.client.deleteSavedTerm.mockRejectedValueOnce(new TypeError("offline"));
    p.del("tar").click();
    await p.answer("Delete");
    expect(p.message().textContent).toBe(
      "The local API could not be reached, so the term may or may not be deleted. Check that it is running, then reload the page.");
  });

  test("the page is busy while the delete runs, so nothing is sent twice", async () => {
    const w = world();
    const p = await mount(w);
    p.choose("flow");
    let finish = () => {};
    w.client.deleteSavedTerm.mockImplementationOnce(() => new Promise((resolve) => { finish = () => resolve({ cache_status: "current" }); }));
    p.del("tar").click();
    await p.answer("Delete");
    expect(p.message().textContent).toBe("Deleting…");
    expect(p.del("tarr").matches(":disabled")).toBe(true);
    finish();
    await flush();
    expect(p.kind.matches(":disabled")).toBe(false);
  });

  test("an index that needs a rebuild is named in the news", async () => {
    const w = world();
    const p = await mount(w);
    p.choose("flow");
    w.client.deleteSavedTerm.mockResolvedValueOnce({ cache_status: "rebuild_required" });
    p.del("tar").click();
    await p.answer("Delete");
    expect(p.message().textContent).toBe("Deleted the Flow “tar”. Refresh from the workbook to update the index.");
  });

  test("a check made before the delete no longer counts", async () => {
    const p = await mount();
    const summary = document.querySelector(".check-summary")!;
    summary.textContent = "1 row in 1 group will be labelled.";
    p.choose("flow");
    p.del("tar").click();
    await p.answer("Delete");
    expect(summary.textContent).toBe("");
  });

  test("the page stays busy until the list has reloaded too", async () => {
    const w = world();
    const p = await mount(w);
    p.choose("flow");
    let arrive = () => {};
    w.client.savedTerms.mockImplementationOnce(() => new Promise((resolve) => {
      arrive = () => resolve({ items: w.now.terms, source_fingerprint: "sf2" });
    }));
    p.del("tar").click();
    await p.answer("Delete");
    expect(p.message().textContent).toBe("Deleted the Flow “tar”.");
    expect(p.kind.matches(":disabled")).toBe(true);
    arrive();
    await flush();
    expect(p.kind.matches(":disabled")).toBe(false);
    expect(document.activeElement).toBe(p.del("tarr"));
  });

  test("a deleted term that the form holds is dropped from the form", async () => {
    const p = await mount();
    const flow = document.querySelector<HTMLInputElement>('input[id$="-flow-input"]')!;
    flow.value = "tar";
    flow.dispatchEvent(new Event("input", { bubbles: true }));
    [...document.querySelectorAll<HTMLElement>("ul[id$='-flow-list'] li")].find((li) => li.textContent === "tar")!
      .dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
    expect(flow.value).toBe("tar");
    p.choose("flow");
    p.del("tar").click();
    await p.answer("Delete");
    expect(flow.value).toBe("");
  });

  test("a failed reload after the delete keeps the news and says what to do", async () => {
    const w = world();
    const p = await mount(w);
    p.choose("flow");
    w.client.labelGroups.mockRejectedValueOnce(new TypeError("offline"));
    p.del("tar").click();
    await p.answer("Delete");
    expect(p.message().textContent).toBe(
      "Deleted the Flow “tar”. The change was saved, but the groups could not be reloaded. Use Reload groups.");
    expect(p.rows().map(([name]) => name)).toEqual(["Expense", "tarr"]);
  });
});
