import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ApiClient } from "../src/api/client";
import type { components } from "../src/api/types";
import { createAppShell, type PageDef } from "../src/shell/app_shell";
import { defaultRoute } from "../src/shell/nav";
import { createStore } from "../src/state/app_state";

type Status = components["schemas"]["WorkbookStatus"];
const status = (patch: Partial<Status> = {}): Status => ({
  ready: true, fingerprint: "fp", taxonomy_fingerprint: "tf", transaction_count: 340, cache_status: "current", ...patch,
});
const flush = () => new Promise((r) => setTimeout(r, 0));

function page(id: string, title: string, group: PageDef["group"], icon: PageDef["icon"]): PageDef {
  return { id, title, group, icon, render: (c) => { const h = document.createElement("h1"); h.textContent = title; c.replaceChildren(h); } };
}
const PAGES: PageDef[] = [
  page("start", "Get started", "start", "start"),
  page("import", "Import", "work", "import"),
  page("organize", "Organize", "work", "organize"),
  page("ledger", "Ledger", "work", "ledger"),
  page("analytics", "Analytics", "insight", "analytics"),
];

function client(overrides: Record<string, unknown> = {}) {
  return {
    status: vi.fn(async () => status()),
    refresh: vi.fn(async () => ({})),
    labelGroups: vi.fn(async () => ({ items: [], page: 1, page_size: 1, total: 12, unidentified_count: 0, source_fingerprint: "s", taxonomy_fingerprint: "t" })),
    ...overrides,
  } as unknown as ApiClient;
}

async function mount(c = client(), hash = "#ledger") {
  location.hash = hash;
  const root = document.createElement("div");
  document.body.replaceChildren(root);
  const store = createStore({ status: null, statusError: null });
  const shell = createAppShell(root, PAGES, { client: c, store });
  await flush();
  await flush();
  return { root, store, shell };
}

const navLinks = () => [...document.querySelectorAll<HTMLAnchorElement>("nav[aria-label='Sections'] a")];

describe("app shell", () => {
  beforeEach(() => { delete document.body.dataset.navOpen; });

  it("renders groups in order with the active page marked", async () => {
    await mount();
    expect([...document.querySelectorAll(".nav-group-title")].map((h) => h.textContent)).toEqual(["Work", "Insight"]);
    expect(navLinks().map((a) => a.querySelector(".nav-label")!.textContent)).toEqual(["Get started", "Import", "Organize", "Ledger", "Analytics"]);
    expect(navLinks().find((a) => a.getAttribute("aria-current") === "page")!.dataset.page).toBe("ledger");
    expect(document.querySelector("main#main h1")!.textContent).toBe("Ledger");
    expect(document.title).toBe("Ledger · Finance");
    expect(document.querySelector<HTMLAnchorElement>(".skip-link")!.getAttribute("href")).toBe("#main");
  });

  it("defaultRoute sends an empty workbook to start", () => {
    expect(defaultRoute(status({ transaction_count: 0 }))).toBe("start");
    expect(defaultRoute(status({ transaction_count: 3 }))).toBe("ledger");
    expect(defaultRoute(null)).toBe("start");
  });

  it("shows badges with accessible counts and hides them on failure", async () => {
    await mount();
    const organize = document.querySelector<HTMLElement>("[data-page='organize'] .badge")!;
    const ledger = document.querySelector<HTMLElement>("[data-page='ledger'] .badge")!;
    expect(organize.hidden).toBe(false);
    expect(organize.textContent).toBe("12");
    expect(ledger.textContent).toBe("340");
    // A span's aria-label is ignored in a link's name; the count is spoken from hidden text instead.
    expect(organize.getAttribute("aria-hidden")).toBe("true");
    const spoken = (page: string) => document.querySelector(`[data-page='${page}'] .visually-hidden`)!.textContent;
    expect(spoken("organize")).toBe(", 12 groups need review");
    expect(spoken("ledger")).toBe(", 340 transactions");

    await mount(client({ labelGroups: vi.fn(async () => { throw new Error("down"); }), status: vi.fn(async () => { throw new Error("down"); }) }));
    expect(document.querySelector<HTMLElement>("[data-page='organize'] .badge")!.hidden).toBe(true);
    expect(document.querySelector<HTMLElement>("[data-page='ledger'] .badge")!.hidden).toBe(true);
  });

  it("menu button opens the off-canvas nav; overlay, link and Escape close it", async () => {
    await mount();
    const button = document.querySelector<HTMLButtonElement>(".menu-button")!;
    expect(button.getAttribute("aria-controls")).toBe("sidebar");
    button.click();
    expect(button.getAttribute("aria-expanded")).toBe("true");
    expect(document.body.dataset.navOpen).toBe("true");
    document.querySelector<HTMLElement>(".nav-overlay")!.click();
    expect(button.getAttribute("aria-expanded")).toBe("false");
    button.click();
    navLinks()[1]!.click();
    expect(document.body.dataset.navOpen).toBeUndefined();
    button.click();
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    expect(button.getAttribute("aria-expanded")).toBe("false");
    expect(document.activeElement).toBe(button);
  });

  it("status line reports an unreachable API in words", async () => {
    const { store } = await mount();
    store.set({ statusError: "The local API could not be reached." });
    const line = document.querySelector<HTMLElement>(".sidebar [role='status']")!;
    expect(line.textContent).toContain("could not be reached");
    expect(line.dataset.tone).toBe("warn");
  });

  it("every icon is hidden from assistive tech", async () => {
    await mount();
    const icons = [...document.querySelectorAll("svg")];
    expect(icons.length).toBeGreaterThanOrEqual(6);
    for (const svg of icons) expect(svg.getAttribute("aria-hidden")).toBe("true");
  });

  it("an empty hash lands on start for an empty workbook", async () => {
    await mount(client({ status: vi.fn(async () => status({ transaction_count: 0 })) }), "");
    expect(document.querySelector("main#main h1")!.textContent).toBe("Get started");
  });
});

import { ApiProblem } from "../src/api/client";

describe("app shell gateway errors", () => {
  it("a proxy 502 reads as an unreachable API", async () => {
    await mount(client({ status: vi.fn(async () => { throw new ApiProblem(502, "http_error", "Request failed with status 502."); }) }));
    const line = document.querySelector<HTMLElement>(".sidebar [role='status']")!;
    expect(line.textContent).toBe("The local API could not be reached.");
    expect(line.dataset.tone).toBe("warn");
  });
});

describe("app shell focus", () => {
  it("navigating to another page moves focus to the main area", async () => {
    await mount();
    location.hash = "#import";
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    expect(document.querySelector("main#main h1")!.textContent).toBe("Import");
    expect(document.activeElement).toBe(document.querySelector("main#main"));
  });
});

describe("app shell motion", () => {
  it("navigation updates the page bar title and restarts page-enter", async () => {
    await mount();
    const bar = document.querySelector<HTMLElement>(".page-bar")!;
    const main = document.querySelector<HTMLElement>("main#main")!;
    expect(bar.getAttribute("aria-hidden")).toBe("true");
    expect(bar.textContent).toBe("Ledger");
    expect(main.dataset.enter).toBeTruthy();
    main.dataset.enter = "stale";
    location.hash = "#import";
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    expect(bar.textContent).toBe("Import");
    expect(main.dataset.enter).not.toBe("stale");
    expect(bar.nextElementSibling).toBe(main);
  });

  it("scrolling sets and clears body[data-scrolled]", async () => {
    await mount();
    const scrollTo = async (y: number) => {
      Object.defineProperty(window, "scrollY", { value: y, configurable: true });
      window.dispatchEvent(new Event("scroll"));
      await new Promise((r) => setTimeout(r, 30));
    };
    await scrollTo(100);
    expect(document.body.dataset.scrolled).toBe("true");
    await scrollTo(0);
    expect(document.body.dataset.scrolled).toBeUndefined();
  });
});
