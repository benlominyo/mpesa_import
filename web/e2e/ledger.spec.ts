import { expect, test } from "@playwright/test";
import { useWorkbook } from "./support";

test.beforeEach(async ({ request }) => {
  await useWorkbook(request, "period_alias");
});

test.afterAll(async ({ request }) => {
  await useWorkbook(request, "supported");
});

test("text-dated rows show ISO dates in order", async ({ page }) => {
  await page.goto("/#ledger");
  const table = page.getByRole("table", { name: /Ledger transactions/ });
  await expect(table).toBeVisible();
  const dates = table.locator("tbody tr td:first-child");
  await expect(dates).toHaveText(["2026-01-05", "2026-02-02"]);
});

test("ledger offers no edit control", async ({ page }) => {
  await page.goto("/#ledger");
  const rows = page.locator(".ledger-table tbody tr");
  await expect(rows).toHaveCount(2);
  await expect(page.locator(".ledger-table tbody").locator("input, select, textarea, button")).toHaveCount(0);
  await expect(page.getByRole("link", { name: "R dashboard" })).toHaveAttribute("href", "http://127.0.0.1:7878/");
});

test("search with no match shows the empty state", async ({ page }) => {
  await page.goto("/#ledger");
  await page.getByLabel("Search descriptions").fill("nothing-matches-this");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.locator(".load-state")).toHaveText("No transactions match this search.");
});
