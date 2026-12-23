/** Every page opens the same way: one h1, a sentence saying what the page is for, optional actions. */
export function createPageHeader(opts: { id: string; title: string; lede: string; actions?: HTMLElement[] }): HTMLElement {
  const header = document.createElement("header");
  header.className = "page-header";
  const text = document.createElement("div");
  text.className = "page-header-text";
  const h1 = document.createElement("h1");
  h1.id = opts.id;
  h1.textContent = opts.title;
  const lede = document.createElement("p");
  lede.className = "lede";
  lede.textContent = opts.lede;
  text.append(h1, lede);
  header.append(text);
  if (opts.actions?.length) {
    const actions = document.createElement("div");
    actions.className = "page-header-actions";
    actions.append(...opts.actions);
    header.append(actions);
  }
  return header;
}
