import { expect, test } from "@playwright/test";
import { touchWorkbook, useWorkbook } from "./support";

test.beforeEach(async ({ request }) => {
  await useWorkbook(request, "supported");
});

test("get started lists the four steps and Refresh completes step 1", async ({ page }) => {
  touchWorkbook(); // the index is now stale, so step 1 is to do
  await page.goto("/#start");
  const main = page.locator("main#main");
  await expect(main.getByRole("heading", { level: 1, name: "Get started" })).toBeVisible();
  const steps = main.locator("ol.start-steps > li");
  await expect(steps).toHaveCount(4);
  await expect(steps.nth(0)).toContainText("Load your workbook");
  await expect(steps.nth(0)).toContainText("To do");
  await expect(steps.nth(1)).toContainText("Import a statement");
  await expect(main).toContainText("Purpose, Flow, Merchant and Tags start empty.");
  await steps.nth(0).getByRole("button", { name: "Refresh from workbook" }).click();
  await expect(steps.nth(0)).toContainText("Done");
  await expect(steps.nth(1)).toContainText("Done");
  await expect(steps.nth(1).getByRole("link", { name: "Import a statement" })).toHaveAttribute("href", "#import");
});
