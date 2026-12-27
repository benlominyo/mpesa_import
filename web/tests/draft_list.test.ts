import { describe, expect, test } from "vitest";
import { createDraftList } from "../src/components/draft_list";
import { createDraftStore } from "../src/state/taxonomy_drafts";

describe("draft list", () => {
  test("shows entries, removes on click, hides when empty", () => {
    const store = createDraftStore();
    const list = createDraftList(store, (e) => `${e.dimension}: ${e.display_name}`);
    expect(list.element.hidden).toBe(true);
    store.add("tag", "Safari", null);
    expect(list.element.hidden).toBe(false);
    expect(list.element.querySelector("h3")!.textContent).toBe("New entries (1)");
    expect(list.element.textContent).toContain("Only entries that a row uses are saved.");
    const remove = list.element.querySelector("button")!;
    expect(remove.getAttribute("aria-label")).toBe("Remove tag: Safari");
    remove.click();
    expect(store.entries()).toHaveLength(0);
    expect(list.element.hidden).toBe(true);
  });

  test("setDisabled locks every Remove button, including ones rendered later", () => {
    const store = createDraftStore();
    const list = createDraftList(store, (e) => e.display_name);
    store.add("tag", "Safari", null);
    list.setDisabled(true);
    store.add("tag", "Trip", null);
    expect([...list.element.querySelectorAll("button")].map((b) => b.disabled)).toEqual([true, true]);
    list.setDisabled(false);
    expect(list.element.querySelector("button")!.disabled).toBe(false);
  });
});
