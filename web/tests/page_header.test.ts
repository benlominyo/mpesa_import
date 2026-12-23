import { describe, expect, it, vi } from "vitest";
import type { ApiClient } from "../src/api/client";
import { createPageHeader } from "../src/components/page_header";
import { createStatusChip, type ChipKind } from "../src/components/status_chip";
import { createAnalyticsPage } from "../src/features/analytics/analytics_page";
import { createImportPage } from "../src/features/import/import_page";
import { createLedgerPage } from "../src/features/ledger/ledger_page";
import { createOrganizePage } from "../src/features/organize/organize_page";

const client = {
  transactions: vi.fn(async () => ({ items: [], page: 1, page_size: 25, total: 0 })),
  taxonomy: vi.fn(async () => ({ purpose_tree: [], flow_choices: [], tag_choices: [], merchant_choices: [], taxonomy_fingerprint: "t" })),
  labelGroups: vi.fn(async () => ({ items: [], page: 1, page_size: 25, total: 0, unidentified_count: 0, source_fingerprint: "s", taxonomy_fingerprint: "t" })),
  monthlyAnalytics: vi.fn(),
  status: vi.fn(),
} as unknown as ApiClient;

describe("page header", () => {
  it("renders one h1, the lede and actions", () => {
    const action = document.createElement("button");
    const header = createPageHeader({ id: "x-heading", title: "Ledger", lede: "Your transactions.", actions: [action] });
    expect(header.tagName).toBe("HEADER");
    expect(header.querySelectorAll("h1")).toHaveLength(1);
    expect(header.querySelector("h1")!.id).toBe("x-heading");
    expect(header.querySelector("p.lede")!.textContent).toBe("Your transactions.");
    expect(header.contains(action)).toBe(true);
  });
});

describe("status chip", () => {
  it.each<[ChipKind, string]>([
    ["approved", "Approved"], ["pending", "Pending review"], ["suggested", "Suggested"],
    ["duplicate", "Duplicate?"], ["attention", "Mixed"], ["done", "Done"],
  ])("%s renders its text and kind", (kind, text) => {
    const chip = createStatusChip(kind, text);
    expect(chip.classList.contains("status-chip")).toBe(true);
    expect(chip.dataset.kind).toBe(kind);
    expect(chip.textContent).toContain(text);
    for (const glyph of chip.querySelectorAll("[aria-hidden]")) expect(glyph.getAttribute("aria-hidden")).toBe("true");
  });
});

describe("pages", () => {
  it.each([
    ["Ledger", "Your transactions. Edit a row's date, description or amounts.", () => createLedgerPage(client)],
    ["Import", "Bring in one M-Pesa statement. Review every row before it is added.", () => createImportPage(client)],
    ["Organize", "Label rows that share a description, all at once.", () => createOrganizePage(client)],
    ["Analytics", "Totals for a month and where the money went.", () => createAnalyticsPage(client)],
  ])("%s has exactly one h1 and its lede", (title, lede, build) => {
    const { element } = build();
    expect([...element.querySelectorAll("h1")].map((h) => h.textContent)).toEqual([title]);
    expect(element.querySelector(".page-header .lede")!.textContent).toBe(lede);
  });

  it("an empty ledger says how to add rows", async () => {
    const page = createLedgerPage(client);
    await page.load();
    expect(page.element.querySelector(".load-state")!.textContent).toBe("No transactions yet. Import a statement to add rows.");
  });
});

describe("organize table", () => {
  it("names the signed amount column Amount, not Spend", () => {
    const { element } = createOrganizePage(client);
    expect([...element.querySelectorAll("thead th")].map((th) => th.textContent)).toContain("Amount");
    expect([...element.querySelectorAll("thead th")].map((th) => th.textContent)).not.toContain("Spend");
  });
});
