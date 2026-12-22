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
    key("ArrowDown");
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
