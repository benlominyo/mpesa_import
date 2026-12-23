import { expect, test, type Page } from "@playwright/test";
import { makeStatement, sha256, touchWorkbook, useWorkbook, WORKBOOK } from "./support";

test.beforeEach(async ({ request }) => {
  await useWorkbook(request, "import_review");
});

test.afterAll(async ({ request }) => {
  await useWorkbook(request, "supported");
});

function row(page: Page, description: string) {
  return page.locator(".import-table tbody tr", { hasText: description });
}

async function openPreview(page: Page) {
  await page.goto("/#import");
  await page.getByLabel("M-Pesa statement (PDF)").setInputFiles(makeStatement());
  await page.getByRole("button", { name: "Create preview" }).click();
  await expect(page.locator(".load-state")).toHaveText("Preview ready: 3 rows to review.");
}

async function reviewAll(page: Page) {
  // Duplicate: Skip.
  await row(page, "Synthetic groceries").getByLabel("Skip").check();
  // Rule suggestion: use it (Merchant only, so a Purpose is still needed).
  const market = row(page, "Synthetic market stall");
  await expect(market.locator(".suggestion")).toContainText("Suggested by approved rule");
  await expect(market.locator(".suggestion")).toContainText("Synthetic Market");
  await expect(market.getByText("Needs a decision.")).toBeVisible();
  // Batch: select both remaining rows, set Purpose, confirm.
  await market.getByRole("checkbox", { name: /^Select/ }).check();
  await row(page, "Synthetic bus fare").getByRole("checkbox", { name: /^Select/ }).check();
  const batch = page.locator(".batch");
  await expect(batch.getByText("2 selected")).toBeVisible();
  const batchPurpose = batch.getByRole("combobox", { name: "Purpose (required)" });
  await batchPurpose.fill("Household › Transport");
  await page.getByRole("option", { name: "Household › Transport" }).click();
  await batch.getByRole("button", { name: "Set these values on selected rows" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("on 2 rows");
  await expect(dialog).toContainText("Household › Transport");
  await dialog.getByRole("button", { name: "Set on 2 rows" }).click();
  await expect(market.getByText("Approved.")).toBeVisible();
  await page.getByRole("button", { name: "Save decisions" }).click();
  await expect(page.locator(".load-state")).toHaveText("Decisions staged. Review the summary, then apply.");
}

test("skip omits the row and apply writes only approved rows", async ({ page, request }) => {
  await openPreview(page);
  const before = await sha256(WORKBOOK);
  await reviewAll(page);
  await expect(row(page, "Synthetic groceries")).toHaveClass(/skipped/);
  await expect(page.locator(".counts")).toContainText("Skipped duplicates1");

  // Cancel leaves the workbook untouched.
  await page.getByRole("button", { name: "Apply 2 reviewed rows" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();
  expect(await sha256(WORKBOOK)).toBe(before);

  await page.getByRole("button", { name: "Apply 2 reviewed rows" }).click();
  await expect(page.getByRole("dialog")).toContainText("2 rows will be added");
  await page.getByRole("dialog").getByRole("button", { name: "Apply to workbook" }).click();
  await expect(page.locator(".load-state")).toHaveText("Applied 2 rows to the workbook and skipped 1.");
  expect(await sha256(WORKBOOK)).not.toBe(before);
  await expect(page.getByRole("button", { name: /^Apply/ })).toBeDisabled();

  const ledger = await (await request.get("http://127.0.0.1:5173/api/v1/transactions", { params: { page: 1, page_size: 25 } })).json();
  const descriptions = ledger.items.map((r: { description: string }) => r.description);
  expect(descriptions.filter((d: string) => d === "Synthetic groceries")).toHaveLength(1);
  expect(descriptions).toContain("Synthetic market stall");
  expect(descriptions).toContain("Synthetic bus fare");
});

test("stale workbook blocks apply and keeps choices", async ({ page }) => {
  await openPreview(page);
  await reviewAll(page);
  touchWorkbook();
  const edited = await sha256(WORKBOOK);
  await page.getByRole("button", { name: "Apply 2 reviewed rows" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Apply to workbook" }).click();
  await expect(page.locator(".load-state")).toContainText("The workbook or taxonomy changed after this preview");
  expect(await sha256(WORKBOOK)).toBe(edited);
  // Choices stay on screen.
  await expect(row(page, "Synthetic groceries").getByLabel("Skip")).toBeChecked();
  await expect(row(page, "Synthetic bus fare").getByRole("combobox", { name: "Purpose (required)" })).toHaveValue("Household › Transport");
  await expect(row(page, "Synthetic bus fare").getByText("Approved.")).toBeVisible();
  await expect(page.getByRole("button", { name: /^Apply/ })).toBeDisabled();
});

test("a new Purpose created during review stages and is apply-ready", async ({ page }) => {
  await openPreview(page);
  await row(page, "Synthetic groceries").getByLabel("Skip").check();
  await row(page, "Synthetic market stall").getByRole("checkbox", { name: /^Select/ }).check();
  await row(page, "Synthetic bus fare").getByRole("checkbox", { name: /^Select/ }).check();
  const batch = page.locator(".batch");
  await batch.getByRole("combobox", { name: "Purpose (required)" }).fill("Transport > Matatu");
  await page.getByRole("option", { name: /^Create/ }).click();
  await expect(batch.getByRole("combobox", { name: "Purpose (required)" })).toHaveValue("Transport › Matatu");
  await batch.getByRole("button", { name: "Set these values on selected rows" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Set on 2 rows" }).click();
  await page.getByRole("button", { name: "Save decisions" }).click();
  await expect(page.locator(".load-state")).toHaveText("Decisions staged. Review the summary, then apply.");
  await expect(page.getByRole("button", { name: "Apply 2 reviewed rows" })).toBeEnabled();
});

test("on a phone, the row filter hides the rows it filters out", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 900 });
  await openPreview(page);
  await page.getByLabel("Show").selectOption("duplicate");
  await expect(page.locator(".import-table tbody tr:visible")).toHaveCount(1);
  await expect(row(page, "Synthetic groceries")).toBeVisible();
});
