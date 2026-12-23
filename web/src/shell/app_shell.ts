import { ApiProblem, type ApiClient } from "../api/client";
import type { AppState, Store } from "../state/app_state";
import { icon } from "./icons";
import { GROUPS, defaultRoute, needsReviewCount, type PageDef } from "./nav";
import { watchScroll } from "./scroll_state";

export type { PageDef } from "./nav";

function el<K extends keyof HTMLElementTagNameMap>(tag: K, className?: string, text?: string) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

const UNREACHABLE = "The local API could not be reached.";

function errorText(error: unknown): string {
  if (!(error instanceof ApiProblem)) return UNREACHABLE;
  // A gateway status with no API error body means the dev proxy found no API behind it.
  if (error.code === "http_error" && error.status >= 502 && error.status <= 504) return UNREACHABLE;
  return error.message;
}

function renderStatus(target: HTMLElement, state: AppState) {
  if (state.statusError) {
    target.textContent = state.statusError;
    target.dataset.tone = "warn";
  } else if (!state.status) {
    target.textContent = "Checking the workbook index…";
    target.dataset.tone = "muted";
  } else if (state.status.cache_status === "current") {
    target.textContent = `Index is up to date (${state.status.transaction_count} rows).`;
    target.dataset.tone = "ok";
  } else {
    target.textContent = `Index is ${state.status.cache_status.replace("_", " ")}. Refresh to read the workbook again.`;
    target.dataset.tone = "warn";
  }
}

function setBadge(badge: HTMLElement, count: number | null, label: (n: number) => string) {
  // The visible chip is decorative; the spoken count lives in the hidden text beside it.
  const spoken = badge.nextElementSibling as HTMLElement | null;
  if (count === null || count <= 0) {
    badge.hidden = true;
    badge.textContent = "";
    if (spoken) spoken.textContent = "";
    return;
  }
  badge.hidden = false;
  badge.textContent = String(count);
  if (spoken) spoken.textContent = `, ${label(count)}`;
}

/**
 * Sidebar layout: skip link, a phone top bar, the sidebar (status, refresh,
 * grouped navigation with badges) and the main area pages render into.
 */
export function createAppShell(root: HTMLElement, pages: PageDef[], deps: { client: ApiClient; store: Store }) {
  const { client, store } = deps;

  const skip = el("a", "skip-link", "Skip to content");
  skip.href = "#main";
  skip.addEventListener("click", (event) => {
    event.preventDefault();
    main.focus();
  });

  const topbar = el("div", "topbar");
  const topName = el("span", "app-name", "Finance");
  const menuButton = el("button", "menu-button");
  menuButton.type = "button";
  menuButton.setAttribute("aria-expanded", "false");
  menuButton.setAttribute("aria-controls", "sidebar");
  menuButton.append(icon("menu"), el("span", undefined, "Menu"));
  topbar.append(topName, menuButton);

  const overlay = el("div", "nav-overlay");

  const sidebar = el("aside", "sidebar");
  sidebar.id = "sidebar";
  const brand = el("a", "brand", "Finance");
  brand.href = "#start";
  const status = el("p", "status-line");
  status.setAttribute("role", "status");
  const refreshButton = el("button", "button secondary refresh-button");
  refreshButton.type = "button";
  refreshButton.append(icon("refresh"), el("span", undefined, "Refresh from workbook"));

  const nav = el("nav", "sidebar-nav");
  nav.id = "sidebar-nav";
  nav.setAttribute("aria-label", "Sections");
  const badges = new Map<string, HTMLElement>();
  for (const group of GROUPS) {
    const members = pages.filter((page) => page.group === group.id);
    if (!members.length) continue;
    const section = el("div", "nav-group");
    const list = el("ul", "nav-list");
    if (group.title) {
      const title = el("p", "nav-group-title", group.title);
      title.id = `nav-group-${group.id}`;
      list.setAttribute("aria-labelledby", title.id);
      section.append(title);
    }
    for (const page of members) {
      const link = el("a", "nav-link");
      link.href = `#${page.id}`;
      link.dataset.page = page.id;
      const badge = el("span", "badge");
      badge.hidden = true;
      badge.setAttribute("aria-hidden", "true");
      badges.set(page.id, badge);
      link.append(icon(page.icon), el("span", "nav-label", page.title), badge, el("span", "visually-hidden"));
      const item = el("li");
      item.append(link);
      list.append(item);
    }
    section.append(list);
    nav.append(section);
  }
  sidebar.append(brand, status, refreshButton, nav);

  const main = el("main", "app-main");
  main.id = "main";
  main.tabIndex = -1;

  // page.render() replaces everything inside main, so the page bar sits beside it.
  const pageBar = el("div", "page-bar");
  pageBar.setAttribute("aria-hidden", "true");
  const content = el("div", "content");
  content.append(pageBar, main);

  root.replaceChildren(skip, topbar, overlay, sidebar, content);

  const setMenu = (open: boolean, restoreFocus = false) => {
    menuButton.setAttribute("aria-expanded", String(open));
    if (open) document.body.dataset.navOpen = "true";
    else delete document.body.dataset.navOpen;
    if (!open && restoreFocus) menuButton.focus();
  };
  menuButton.addEventListener("click", () => setMenu(menuButton.getAttribute("aria-expanded") !== "true"));
  overlay.addEventListener("click", () => setMenu(false));
  nav.addEventListener("click", (event) => {
    if ((event.target as Element).closest("a")) setMenu(false);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && menuButton.getAttribute("aria-expanded") === "true") setMenu(false, true);
  });
  window.matchMedia?.("(min-width: 48rem)").addEventListener?.("change", (event) => {
    if (event.matches) setMenu(false);
  });

  const show = () => {
    const wanted = location.hash.replace(/^#/, "") || defaultRoute(store.get().status);
    const page = pages.find((p) => p.id === wanted) ?? pages.find((p) => p.id === defaultRoute(store.get().status)) ?? pages[0]!;
    for (const link of nav.querySelectorAll<HTMLAnchorElement>("a.nav-link")) {
      if (link.dataset.page === page.id) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    document.title = `${page.title} · Finance`;
    pageBar.textContent = page.title;
    page.render(main);
    // Toggle the attribute with a reflow between so the page-enter animation restarts.
    delete main.dataset.enter;
    void main.offsetWidth;
    main.dataset.enter = String(Date.now());
  };

  const refreshBadges = async () => {
    const current = store.get();
    const ok = current.status !== null && !current.statusError;
    setBadge(badges.get("ledger") ?? el("span"), ok ? current.status!.transaction_count : null, (n) => `${n} transactions`);
    const organize = badges.get("organize");
    if (organize) setBadge(organize, ok ? await needsReviewCount(client) : null, (n) => `${n} groups need review`);
  };

  const loadStatus = async () => {
    try {
      store.set({ status: await client.status(), statusError: null });
    } catch (error) {
      store.set({ statusError: errorText(error) });
    }
  };

  const refresh = async () => {
    refreshButton.disabled = true;
    try {
      await client.refresh();
      await loadStatus();
      window.dispatchEvent(new CustomEvent("finance:refreshed"));
    } catch (error) {
      store.set({ statusError: errorText(error) });
    } finally {
      refreshButton.disabled = false;
    }
  };
  refreshButton.addEventListener("click", () => void refresh());

  let lastStatus = store.get().status;
  store.subscribe((state) => {
    renderStatus(status, state);
    if (state.status !== lastStatus) {
      const firstStatus = lastStatus === null;
      lastStatus = state.status;
      // The default route depends on the row count, which arrives after the first render.
      if (firstStatus && !location.hash) show();
    }
    void refreshBadges();
  });
  renderStatus(status, store.get());
  // After a navigation, focus the new page so keyboard and screen-reader users start there.
  window.addEventListener("hashchange", () => { show(); main.focus({ preventScroll: true }); });
  window.addEventListener("finance:refreshed", () => void refreshBadges());
  watchScroll(window, (scrolled) => {
    if (scrolled) document.body.dataset.scrolled = "true";
    else delete document.body.dataset.scrolled;
  });
  show();
  void loadStatus();

  return { show, refreshBadges, refresh };
}
