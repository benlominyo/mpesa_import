import { helpDisclosure } from "./help_disclosure";

export interface ComboOption {
  id: string;
  text: string;
}

interface BaseOptions {
  id: string;
  label: string;
  help: string;
  /** Called each time the list opens or the input changes, so new drafts appear. */
  options: () => ComboOption[];
  allowCreate: boolean;
  createLabel?: (text: string) => string;
  /** Returns the new option id, or null to refuse. */
  onCreate?: (text: string) => string | null;
  /** True when the typed text already names an option some other way, so Create is not offered. */
  createBlocked?: (text: string) => boolean;
  required?: boolean;
}

export interface ComboboxOptions extends BaseOptions {
  onChange?: (id: string | null) => void;
}

export interface MultiComboboxOptions extends BaseOptions {
  /** Receives the full current selection on every add and remove. */
  onChange?: (ids: string[]) => void;
}

type Item = { kind: "option"; option: ComboOption } | { kind: "create"; text: string };

const fold = (text: string) => text.trim().toLocaleLowerCase("en");

function build(opts: BaseOptions, multi: boolean, emit: (selected: string[]) => void) {
  const { id } = opts;
  const root = document.createElement("div");
  root.className = "combobox";
  const label = document.createElement("label");
  label.htmlFor = `${id}-input`;
  label.textContent = opts.label;

  const input = document.createElement("input");
  input.id = `${id}-input`;
  input.type = "text";
  input.className = "combobox-input";
  input.autocomplete = "off";
  input.required = !!opts.required && !multi;
  input.setAttribute("role", "combobox");
  input.setAttribute("aria-autocomplete", "list");
  input.setAttribute("aria-expanded", "false");
  input.setAttribute("aria-controls", `${id}-list`);

  const list = document.createElement("ul");
  list.id = `${id}-list`;
  list.className = "combobox-list";
  list.setAttribute("role", "listbox");
  list.setAttribute("aria-label", opts.label);
  list.hidden = true;

  const help = helpDisclosure(opts.label, opts.help, input);
  const chips = document.createElement("ul");
  chips.className = "chips";
  chips.hidden = !multi;
  chips.setAttribute("aria-label", `Selected ${opts.label}`);
  root.append(label, help.button, help.panel);
  if (multi) root.append(chips);
  root.append(input, list);

  let selected: string[] = [];
  let items: Item[] = [];
  let active = -1;

  const textOf = (optionId: string) => opts.options().find((o) => o.id === optionId)?.text ?? "";
  const restoreText = () => {
    input.value = multi ? "" : selected[0] ? textOf(selected[0]) : "";
  };

  function renderChips() {
    chips.replaceChildren(
      ...selected.map((sel) => {
        const text = textOf(sel) || "(removed)";
        const li = document.createElement("li");
        li.className = "chip";
        const span = document.createElement("span");
        span.textContent = text;
        const button = document.createElement("button");
        button.type = "button";
        button.setAttribute("aria-label", `Remove ${text}`);
        button.textContent = "×";
        button.addEventListener("click", () => {
          selected = selected.filter((s) => s !== sel);
          renderChips();
          emit(selected);
          input.focus();
        });
        li.append(span, button);
        return li;
      }),
    );
  }

  function close() {
    list.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    active = -1;
  }

  function setActive(n: number) {
    active = n;
    list.querySelectorAll("li").forEach((li, i) => li.setAttribute("aria-selected", String(i === n)));
    if (n >= 0) {
      input.setAttribute("aria-activedescendant", `${id}-opt-${n}`);
      // jsdom has no scrollIntoView.
      list.children[n]?.scrollIntoView?.({ block: "nearest" });
    } else input.removeAttribute("aria-activedescendant");
  }

  function open(filter: boolean) {
    const query = filter ? input.value : "";
    const q = fold(query);
    const all = opts.options().filter((o) => !(multi && selected.includes(o.id)));
    items = all.filter((o) => fold(o.text).includes(q)).map((option) => ({ kind: "option", option }));
    const exact = opts.options().some((o) => fold(o.text) === q) || !!opts.createBlocked?.(query);
    if (opts.allowCreate && q !== "" && !exact) items.push({ kind: "create", text: query.trim() });
    if (items.length === 0) return close();
    list.replaceChildren(
      ...items.map((item, n) => {
        const li = document.createElement("li");
        li.id = `${id}-opt-${n}`;
        li.setAttribute("role", "option");
        li.setAttribute("aria-selected", "false");
        li.textContent =
          item.kind === "option" ? item.option.text : (opts.createLabel ?? ((t) => `Create “${t}”`))(item.text);
        // mousedown, not click: the input must not blur first.
        li.addEventListener("mousedown", (e) => {
          e.preventDefault();
          pick(item);
        });
        return li;
      }),
    );
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
    // Typing highlights the exact match, else the first item, so Enter picks it.
    const match = items.findIndex((item) => item.kind === "option" && fold(item.option.text) === q);
    setActive(q === "" ? -1 : Math.max(match, 0));
  }

  function commit(optionId: string) {
    if (multi) {
      if (!selected.includes(optionId)) selected = [...selected, optionId];
      renderChips();
    } else selected = [optionId];
    restoreText();
    close();
    emit(selected);
  }

  function pick(item: Item) {
    if (item.kind === "option") return commit(item.option.id);
    const created = opts.onCreate?.(item.text) ?? null;
    if (created === null) {
      restoreText();
      close();
    } else commit(created);
  }

  input.addEventListener("input", () => open(true));
  input.addEventListener("focus", () => open(false));
  // An optional single field is cleared by committing empty text.
  const commitEmpty = () => {
    if (multi || opts.required || input.value.trim() !== "" || selected.length === 0) return false;
    selected = [];
    emit(selected);
    return true;
  };
  input.addEventListener("blur", () => {
    commitEmpty();
    close();
    restoreText();
  });
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (list.hidden) open(true);
      const n = items.length;
      if (n) setActive(e.key === "ArrowDown" ? (active + 1) % n : active <= 0 ? n - 1 : active - 1);
    } else if (e.key === "Enter") {
      const item = items[active];
      if (!list.hidden && item) {
        e.preventDefault();
        pick(item);
      } else if (commitEmpty()) {
        e.preventDefault();
        close();
      }
    } else if (e.key === "Escape") {
      if (!list.hidden) e.stopPropagation();
      close();
      restoreText();
    }
  });

  return {
    element: root as HTMLElement,
    focus: () => input.focus(),
    get: () => selected,
    set(ids: string[]) {
      selected = ids;
      renderChips();
      restoreText();
    },
  };
}

export function createCombobox(opts: ComboboxOptions) {
  const c = build(opts, false, (sel) => opts.onChange?.(sel[0] ?? null));
  return {
    element: c.element,
    focus: c.focus,
    value: (): string | null => c.get()[0] ?? null,
    setValue: (id: string | null) => c.set(id === null ? [] : [id]),
  };
}

export function createMultiCombobox(opts: MultiComboboxOptions) {
  const c = build(opts, true, (sel) => opts.onChange?.([...sel]));
  return {
    element: c.element,
    focus: c.focus,
    value: (): string[] => [...c.get()],
    setValue: (ids: string[]) => c.set([...ids]),
  };
}
