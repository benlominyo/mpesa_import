import { expect, test } from "@playwright/test";
import { touchWorkbook, useWorkbook } from "./support";

test.beforeEach(async ({ request }) => {
  await useWorkbook(request, "supported");
});

test("get started is import-first and Refresh sits below the steps", async ({ page }) => {
  touchWorkbook(); // the index is now stale; with rows, step 1 still reads Done
  await page.goto("/#start");
  const main = page.locator("main#main");
  await expect(main.getByRole("heading", { level: 1, name: "Get started" })).toBeVisible();
  const steps = main.locator("ol.start-steps > li");
  await expect(steps).toHaveCount(3);
  await expect(steps.nth(0)).toContainText("Import a statement");
  await expect(steps.nth(0)).toContainText("Done");
  await expect(steps.nth(0).getByRole("link", { name: "Import a statement" })).toHaveAttribute("href", "#import");
  await expect(steps.nth(1)).toContainText("Give rows categories");
  await expect(steps.nth(1)).toContainText("To do"); // the supported fixture has groups left to review
  await expect(page.locator("a.nav-link[data-page=organize] .badge")).toBeVisible();
  await expect(main.locator("ol.start-steps button")).toHaveCount(0);
  const refresh = main.locator(".start-refresh").getByRole("button", { name: "Refresh from workbook" });
  await expect(refresh).toBeVisible();
  await refresh.click();
  await expect(refresh).toBeEnabled();
  await expect(refresh).toBeFocused();
  await expect(steps.nth(0)).toContainText("Done");
});
