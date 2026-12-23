import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/components.css";
import { ApiProblem, apiClient } from "./api/client";
import { createAnalyticsPage } from "./features/analytics/analytics_page";
import { createImportPage } from "./features/import/import_page";
import { createLedgerPage } from "./features/ledger/ledger_page";
import { createOrganizePage } from "./features/organize/organize_page";
import { appStore, type AppState } from "./state/app_state";

export interface Page {
  id: string;
  title: string;
  render(container: HTMLElement): void;
}

const pages: Page[] = [];

/** A page is built once and kept, so its controls and choices survive navigation. */
function lazyPage(id: string, title: string, build: () => { element: HTMLElement; load(): Promise<void> }): Page {
  let built: ReturnType<typeof build> | null = null;
  return {
    id,
    title,
    render(container) {
      const first = built === null;
      built ??= build();
      container.replaceChildren(built.element);
      if (first) void built.load();
    },
  };
}

pages.push(lazyPage("ledger", "Ledger", createLedgerPage));
pages.push(lazyPage("organize", "Organize", createOrganizePage));
pages.push(lazyPage("import", "Import", createImportPage));
pages.push(lazyPage("analytics", "Analytics", () => createAnalyticsPage()));

function el<K extends keyof HTMLElementTagNameMap>(tag: K, className?: string, text?: string) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function errorText(error: unknown): string {
  return error instanceof ApiProblem ? error.message : "The local API could not be reached.";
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

async function loadStatus() {
  try {
    appStore.set({ status: await apiClient.status(), statusError: null });
  } catch (error) {
    appStore.set({ statusError: errorText(error) });
  }
}

function mount(root: HTMLElement) {
  const header = el("header", "app-header");
  const title = el("h1", "app-title", "Finance review");
  const status = el("p", "status-line");
  status.setAttribute("role", "status");
  const refresh = el("button", "button", "Refresh from workbook");
  refresh.type = "button";
  refresh.addEventListener("click", async () => {
    refresh.disabled = true;
    try {
      await apiClient.refresh();
      await loadStatus();
      window.dispatchEvent(new CustomEvent("finance:refreshed"));
    } catch (error) {
      appStore.set({ statusError: errorText(error) });
    } finally {
      refresh.disabled = false;
    }
  });
  header.append(title, status, refresh);

  const nav = el("nav", "app-nav");
  nav.setAttribute("aria-label", "Sections");
  const main = el("main", "app-main");
  main.id = "main";

  const show = () => {
    const wanted = location.hash.replace(/^#/, "");
    const page = pages.find((p) => p.id === wanted) ?? pages[0]!;
    for (const link of nav.querySelectorAll("a")) {
      if (link.dataset.page === page.id) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    document.title = `${page.title} · Finance review`;
    page.render(main);
  };
  for (const page of pages) {
    const link = el("a", "nav-link", page.title);
    link.href = `#${page.id}`;
    link.dataset.page = page.id;
    nav.append(link);
  }

  root.replaceChildren(header, nav, main);
  appStore.subscribe((state) => renderStatus(status, state));
  renderStatus(status, appStore.get());
  window.addEventListener("hashchange", show);
  show();
  void loadStatus();
}

const root = document.getElementById("app");
if (root) mount(root);
