import type { DraftStore, NewEntry } from "../state/taxonomy_drafts";

/** Lists entries staged but not yet written, each with a Remove button. */
export function createDraftList(store: DraftStore, describe: (entry: NewEntry) => string) {
  const element = document.createElement("section");
  element.className = "draft-list";
  let disabled = false;
  const render = () => {
    const entries = store.entries();
    element.hidden = entries.length === 0;
    const heading = document.createElement("h3");
    heading.textContent = `New entries (${entries.length})`;
    const note = document.createElement("p");
    note.className = "help-text";
    note.textContent = "Only entries that a row uses are saved.";
    const list = document.createElement("ul");
    for (const entry of entries) {
      const text = describe(entry);
      const li = document.createElement("li");
      const span = document.createElement("span");
      span.textContent = text;
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "button secondary small";
      remove.setAttribute("aria-label", `Remove ${text}`);
      remove.textContent = "Remove";
      remove.disabled = disabled;
      remove.addEventListener("click", () => store.remove(entry.id));
      li.append(span, " ", remove);
      list.append(li);
    }
    element.replaceChildren(heading, note, list);
  };
  store.subscribe(render);
  render();
  /** Locks Remove while a request carrying the drafts is in flight. */
  const setDisabled = (on: boolean) => {
    disabled = on;
    element.querySelectorAll("button").forEach((b) => { b.disabled = on; });
  };
  return { element, setDisabled };
}
