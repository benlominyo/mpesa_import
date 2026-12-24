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

test("ledger rows offer an Edit button and the note says R is analytics only", async ({ page }) => {
  await page.goto("/#ledger");
  await expect(page.locator(".ledger-table tbody tr[data-transaction-id]")).toHaveCount(2);
  await expect(page.locator(".ledger-table tbody tr.month-heading")).toHaveText(["January 2026", "February 2026"]);
  await expect(page.locator(".ledger-table tbody").getByRole("button", { name: /^Edit row/ })).toHaveCount(2);
  await expect(page.locator(".page-note")).toContainText("The R dashboard shows analytics only.");
});

test("search with no match shows the empty state", async ({ page }) => {
  await page.goto("/#ledger");
  await page.getByLabel("Search descriptions").fill("nothing-matches-this");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.locator(".load-state")).toHaveText("No transactions match this search.");
});

test.describe("editing a row", () => {
  test.beforeEach(async ({ request }) => {
    await useWorkbook(request, "supported");
  });

  test("check then apply updates the row", async ({ page }) => {
    await page.goto("/#ledger");
    await page.getByRole("button", { name: "Edit row 2, 2026-01-06" }).click();
    const form = page.getByRole("form", { name: "Edit row" });
    await form.getByLabel("Description").fill("Synthetic market");
    await form.getByLabel("Expense (KES)").fill("99.00");
    await expect(form.getByRole("button", { name: "Apply" })).toBeDisabled();
    await form.getByRole("button", { name: "Check" }).click();
    await expect(form.getByRole("status")).toContainText("Ready to apply");
    await form.getByRole("button", { name: "Apply" }).click();
    await expect(page.locator(".load-state")).toHaveText(/Row updated\./);
    const row = page.locator(".ledger-table tbody tr").filter({ hasText: "Synthetic market" });
    await expect(row).toContainText("99.00");
    await expect(form).toHaveCount(0);
  });

  test("a date in another month is refused and the inputs are kept", async ({ page }) => {
    await page.goto("/#ledger");
    await page.getByRole("button", { name: "Edit row 2, 2026-01-06" }).click();
    const form = page.getByRole("form", { name: "Edit row" });
    await form.getByLabel("Date").fill("2026-02-06");
    await form.getByLabel("Description").fill("Synthetic kept text");
    await form.getByRole("button", { name: "Check" }).click();
    await expect(form.getByRole("status")).toContainText("outside the month");
    await expect(form.getByLabel("Description")).toHaveValue("Synthetic kept text");
    await expect(form.getByRole("button", { name: "Apply" })).toBeDisabled();
  });
});
