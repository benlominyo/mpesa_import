import { expect, test, type Page } from "@playwright/test";
import { sha256, touchWorkbook, useWorkbook, WORKBOOK } from "./support";

test.beforeEach(async ({ request }) => {
  await useWorkbook(request, "organize");
});

test.afterAll(async ({ request }) => {
  await useWorkbook(request, "supported");
});

function group(page: Page, description: string) {
  return page.locator(".organize-table tbody tr", { hasText: description });
}

async function open(page: Page) {
  await page.goto("/#organize");
  await expect(page.locator(".organize-page .load-state")).toHaveText("Showing 3 of 3 groups.");
}

async function search(page: Page, text: string) {
  await page.getByLabel("Search descriptions").fill(text);
  await page.getByRole("button", { name: "Search", exact: true }).click();
}

test("label a group with a new Purpose: check, then apply", async ({ page }) => {
  await open(page);
  await search(page, "rent");
  await expect(page.locator(".organize-table tbody tr")).toHaveCount(1);
  await group(page, "Synthetic rent").getByRole("checkbox", { name: "Select Synthetic rent" }).check();
  await expect(page.getByText("1 group selected (1 row)")).toBeVisible();

  const purpose = page.getByRole("combobox", { name: "Purpose (required)" });
  await purpose.fill("Food > Snacks");
  await page.getByRole("option", { name: /^Create/ }).click();
  await expect(purpose).toHaveValue("Food › Snacks");
  const apply = page.getByRole("button", { name: "Apply" });
  await expect(apply).toBeDisabled();

  await page.getByRole("button", { name: "Check" }).click();
  await expect(page.locator(".check-summary")).toHaveText("1 row in 1 group will be labelled; 1 new entry will be created.");
  await expect(apply).toBeEnabled();

  // Any edit after the check needs a new check.
  await group(page, "Synthetic rent").getByRole("checkbox").uncheck();
  await expect(apply).toBeDisabled();
  await group(page, "Synthetic rent").getByRole("checkbox").check();
  await expect(apply).toBeDisabled();
  await page.getByRole("button", { name: "Check" }).click();
  await expect(apply).toBeEnabled();

  const before = await sha256(WORKBOOK);
  await apply.click();
  await expect(page.locator(".organize-page .load-state")).toHaveText("Labelled 1 row.");
  expect(await sha256(WORKBOOK)).not.toBe(before);
  await expect(page.getByText("New entries (1)")).toBeHidden();
  await expect(page.getByText("0 groups selected (0 rows)")).toBeVisible();

  // The group has left Needs labels, and shows its value under All groups.
  await search(page, "");
  await expect(page.locator(".organize-table tbody tr")).toHaveCount(2);
  await expect(group(page, "Synthetic rent")).toHaveCount(0);
  await page.getByLabel("Show", { exact: true }).selectOption("all");
  await expect(group(page, "Synthetic rent")).toContainText("Food › Snacks");

  await page.goto("/#ledger");
  await expect(page.locator(".ledger-table tbody tr", { hasText: "Synthetic rent" })).toContainText("Food › Snacks");
});

test("a workbook change between check and apply keeps the choices", async ({ page }) => {
  await open(page);
  await group(page, "Synthetic groceries").getByRole("checkbox").check();
  await group(page, "Synthetic salary").getByRole("checkbox").check();
  const purpose = page.getByRole("combobox", { name: "Purpose (required)" });
  await purpose.fill("Food › Groceries");
  await page.getByRole("option", { name: "Food › Groceries" }).click();
  await page.getByRole("button", { name: "Check" }).click();
  await expect(page.locator(".check-summary")).toHaveText("2 rows in 2 groups will be labelled; 0 new entries will be created.");

  touchWorkbook();
  const edited = await sha256(WORKBOOK);
  await page.getByRole("button", { name: "Apply" }).click();
  await expect(page.locator(".organize-page .load-state")).toHaveText("The workbook changed. Reload the groups, then check again.");
  expect(await sha256(WORKBOOK)).toBe(edited);
  await expect(page.getByRole("button", { name: "Apply" })).toBeDisabled();
  await expect(group(page, "Synthetic groceries").getByRole("checkbox")).toBeChecked();
  await expect(purpose).toHaveValue("Food › Groceries");

  await page.getByRole("button", { name: "Reload groups" }).click();
  await expect(page.locator(".organize-page .load-state")).toHaveText("Showing 3 of 3 groups.");
  await expect(group(page, "Synthetic groceries").getByRole("checkbox")).toBeChecked();
  await expect(group(page, "Synthetic salary").getByRole("checkbox")).toBeChecked();
  await expect(purpose).toHaveValue("Food › Groceries");
  await expect(page.getByText("2 groups selected (2 rows)")).toBeVisible();
  await page.getByRole("button", { name: "Check" }).click();
  await expect(page.getByRole("button", { name: "Apply" })).toBeEnabled();
});
