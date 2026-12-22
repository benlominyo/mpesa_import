import { describe, expect, test, vi } from "vitest";
import { createCombobox, createMultiCombobox, type ComboOption } from "../src/components/combobox";

const base: ComboOption[] = [
  { id: "a", text: "Groceries" },
  { id: "b", text: "Rent" },
];

function mount(extra: Record<string, unknown> = {}) {
  let options = [...base];
  const combo = createCombobox({
    id: "c1",
    label: "Purpose",
    help: "Pick one",
    options: () => options,
    allowCreate: true,
    ...extra,
  });
  document.body.replaceChildren(combo.element);
  const input = combo.element.querySelector("input") as HTMLInputElement;
  const type = (text: string) => {
    input.value = text;
    input.dispatchEvent(new Event("input", { bubbles: true }));
  };
  const key = (k: string) => input.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true }));
  const items = () => [...combo.element.querySelectorAll("li[role=option]")].map((li) => li.textContent);
  return { combo, input, type, key, items, add: (o: ComboOption) => options.push(o) };
}

describe("combobox", () => {
  test("has combobox ARIA wiring and a label", () => {
    const { combo, input } = mount();
    expect(input.getAttribute("role")).toBe("combobox");
    expect(input.getAttribute("aria-autocomplete")).toBe("list");
    expect(input.getAttribute("aria-expanded")).toBe("false");
    const list = combo.element.querySelector("ul[role=listbox]") as HTMLElement;
    expect(input.getAttribute("aria-controls")).toBe(list.id);
    expect(combo.element.querySelector("label")?.textContent).toBe("Purpose");
  });

  test("filters case-insensitively and offers Create only without an exact match", () => {
    const { type, items, input } = mount();
    type("groc");
    expect(items()).toEqual(["Groceries", "Create “groc”"]);
    expect(input.getAttribute("aria-expanded")).toBe("true");
    type(" groceries ");
    expect(items()).toEqual(["Groceries"]);
  });

  test("option ids are unique and aria-activedescendant follows arrows", () => {
    const { type, key, input, combo } = mount();
    type("");
    key("ArrowDown");
    key("ArrowDown");
    const ids = [...combo.element.querySelectorAll("li")].map((li) => li.id);
    expect(new Set(ids).size).toBe(ids.length);
    expect(ids[0]).toBe("c1-opt-0");
    expect(input.getAttribute("aria-activedescendant")).toBe(ids[1]);
  });

  test("supports keyboard pick and Escape restore", () => {
    const onChange = vi.fn();
    const { combo, type, key, input } = mount({ onChange });
    type("ren");
    key("Enter");
    expect(combo.value()).toBe("b");
    expect(input.value).toBe("Rent");
    expect(onChange).toHaveBeenCalledWith("b");
    type("zzz");
    key("Escape");
    expect(input.value).toBe("Rent");
    expect(input.getAttribute("aria-expanded")).toBe("false");
    expect(combo.value()).toBe("b");
  });

  test("blur with unmatched text keeps the previous value", () => {
    const { combo, type, input } = mount({ allowCreate: false });
    combo.setValue("a");
    type("nothing");
    input.dispatchEvent(new Event("blur"));
    expect(combo.value()).toBe("a");
    expect(input.value).toBe("Groceries");
  });

  test("calls onCreate and selects the returned id", () => {
    let ctx: ReturnType<typeof mount>;
    const onCreate = vi.fn((text: string) => {
      ctx.add({ id: "new1", text });
      return "new1";
    });
    ctx = mount({ onCreate });
    ctx.type("Fuel");
    ctx.key("ArrowDown");
    ctx.key("Enter");
    expect(onCreate).toHaveBeenCalledWith("Fuel");
    expect(ctx.combo.value()).toBe("new1");
    expect(ctx.input.value).toBe("Fuel");
  });

  test("refused create keeps the old value", () => {
    const { combo, type, key } = mount({ onCreate: () => null });
    combo.setValue("a");
    type("Fuel");
    key("ArrowDown");
    key("Enter");
    expect(combo.value()).toBe("a");
  });

  test("multi: adds chips and removes by button", () => {
    const onChange = vi.fn();
    const multi = createMultiCombobox({ id: "m1", label: "Tags", help: "h", options: () => base, allowCreate: false, onChange });
    document.body.replaceChildren(multi.element);
    const input = multi.element.querySelector("input") as HTMLInputElement;
    input.value = "rent";
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }));
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    expect(multi.value()).toEqual(["b"]);
    expect(onChange).toHaveBeenLastCalledWith(["b"]);
    expect(input.value).toBe("");
    const remove = multi.element.querySelector("button[aria-label='Remove Rent']") as HTMLButtonElement;
    expect(remove).not.toBeNull();
    remove.click();
    expect(multi.value()).toEqual([]);
    expect(onChange).toHaveBeenLastCalledWith([]);
    multi.setValue(["a", "b"]);
    expect(multi.element.querySelectorAll(".chip").length).toBe(2);
  });
});

describe("combobox clearing", () => {
  test("optional: empty blur or Enter clears; required keeps the value", () => {
    for (const [required, expected] of [[false, null], [true, "a"]] as const) {
      const onChange = vi.fn();
      const { combo, input, type, key } = mount({ required, onChange });
      combo.setValue("a");
      type("");
      key("Enter");
      input.dispatchEvent(new Event("blur"));
      expect(combo.value()).toBe(expected);
      expect(onChange).toHaveBeenCalledTimes(required ? 0 : 1);
      if (required) expect(input.value).toBe("Groceries");
      else expect(onChange).toHaveBeenCalledWith(null);
    }
  });
});

describe("combobox highlighting and keyboard", () => {
  const active = (input: HTMLInputElement) => input.getAttribute("aria-activedescendant");
  const selectedTexts = (root: HTMLElement) =>
    [...root.querySelectorAll("li[role=option]")].filter((li) => li.getAttribute("aria-selected") === "true").map((li) => li.textContent);

  test("typing highlights an exact match, otherwise the first option, and Enter picks it", () => {
    const { combo, type, key, input } = mount({ options: () => [{ id: "x", text: "Rent deposit" }, { id: "b", text: "Rent" }] });
    type("rent");
    expect(selectedTexts(combo.element)).toEqual(["Rent"]);
    expect(active(input)).toBe("c1-opt-1");
    type("ren");
    expect(selectedTexts(combo.element)).toEqual(["Rent deposit"]);
    key("Enter");
    expect(combo.value()).toBe("x");
  });

  test("Escape still restores and Tab still leaves without picking", () => {
    const { combo, type, key, input } = mount();
    combo.setValue("a");
    type("ren");
    key("Escape");
    expect(combo.value()).toBe("a");
    expect(input.value).toBe("Groceries");
    type("ren");
    key("Tab");
    input.dispatchEvent(new Event("blur"));
    expect(combo.value()).toBe("a");
  });

  test("ArrowUp wraps to the last option and aria-selected follows", () => {
    const { combo, type, key, input } = mount({ allowCreate: false });
    type("");
    key("ArrowUp");
    expect(active(input)).toBe("c1-opt-1");
    expect(selectedTexts(combo.element)).toEqual(["Rent"]);
    key("ArrowDown");
    expect(selectedTexts(combo.element)).toEqual(["Groceries"]);
  });

  test("does not open, or claim to be expanded, with nothing to show", () => {
    const { combo, type, input } = mount({ allowCreate: false });
    type("zzz");
    expect(input.getAttribute("aria-expanded")).toBe("false");
    expect((combo.element.querySelector("ul[role=listbox]") as HTMLElement).hidden).toBe(true);
    const none = mount({ options: () => [], allowCreate: false });
    none.input.dispatchEvent(new Event("focus"));
    expect(none.input.getAttribute("aria-expanded")).toBe("false");
  });

  test("scrolls the active option into view when the browser supports it", () => {
    const { type, key } = mount();
    type("");
    expect(() => key("ArrowDown")).not.toThrow(); // jsdom may lack scrollIntoView
    const scroll = vi.fn();
    const proto = HTMLElement.prototype as unknown as { scrollIntoView?: unknown };
    const saved = proto.scrollIntoView;
    proto.scrollIntoView = scroll;
    try {
      key("ArrowDown");
      expect(scroll).toHaveBeenCalledWith({ block: "nearest" });
    } finally {
      proto.scrollIntoView = saved;
    }
  });

  test("option text that looks like HTML is shown as text", () => {
    const xss = "<img src=x onerror=alert(1)>";
    const { combo, type, items } = mount({ options: () => [{ id: "x", text: xss }], allowCreate: false });
    type("img");
    expect(items()).toEqual([xss]);
    expect(combo.element.querySelector("img")).toBeNull();
  });

  test("single onChange receives a string, then null when cleared", () => {
    const seen: (string | null)[] = [];
    const { combo, type, key, input } = mount({ onChange: (id: string | null) => seen.push(id) });
    type("rent");
    key("Enter");
    type("");
    input.dispatchEvent(new Event("blur"));
    expect(seen).toEqual(["b", null]);
    expect(combo.value()).toBeNull();
  });
});

describe("multi combobox chips", () => {
  const mountMulti = (options: ComboOption[] = base) => {
    const multi = createMultiCombobox({ id: "m2", label: "Tags", help: "h", options: () => options, allowCreate: false });
    document.body.replaceChildren(multi.element);
    return multi;
  };

  test("the chip list is labelled and removing a chip returns focus to the input", () => {
    const multi = mountMulti();
    multi.setValue(["a", "b"]);
    const chips = multi.element.querySelector("ul.chips")!;
    expect(chips.getAttribute("aria-label")).toBe("Selected Tags");
    (multi.element.querySelector("button[aria-label='Remove Rent']") as HTMLButtonElement).click();
    expect(document.activeElement).toBe(multi.element.querySelector("input"));
    expect(multi.value()).toEqual(["a"]);
  });

  test("a chip whose option is gone shows (removed), not its ID", () => {
    const multi = mountMulti();
    multi.setValue(["tag-0123456789abcdef0123456789abcdef"]);
    const chip = multi.element.querySelector(".chip")!;
    expect(chip.querySelector("span")!.textContent).toBe("(removed)");
    expect(chip.textContent).not.toContain("tag-0123");
    expect(chip.querySelector("button")!.getAttribute("aria-label")).toBe("Remove (removed)");
  });
});
