import { expect, test } from "@playwright/test";
import { useWorkbook } from "./support";

test.beforeEach(async ({ request }) => {
  await useWorkbook(request, "period_alias");
});

test.afterAll(async ({ request }) => {
  await useWorkbook(request, "supported");
});

test("each control keeps its value after mouse and keyboard selection", async ({ page }) => {
  await page.goto("/e2e/harness/review-controls.html");
  const purpose = page.getByLabel("Purpose (required)");
  await expect(purpose).toBeVisible();
  const purposeOptions = await purpose.locator("option").evaluateAll((os) => os.map((o) => (o as HTMLOptionElement).value));
  expect(purposeOptions).toEqual(["", "purpose_test"]);

  // Mouse-style selection on Purpose.
  await purpose.selectOption(purposeOptions[1]!);
  // Keyboard selection on Merchant: type-ahead works on every platform, while
  // ArrowDown opens the popup on macOS.
  const merchant = page.getByLabel("Merchant (optional)");
  await merchant.focus();
  await page.keyboard.type("Synth");
  await page.keyboard.press("Tab");
  const before = JSON.parse((await page.locator("#values").textContent())!);
  expect(before.purposeLeafId).toBe("purpose_test");
  expect(before.merchantId).toBe("merchant_test");

  // Moving focus around and back must not reset any control.
  await page.keyboard.press("Shift+Tab");
  await page.keyboard.press("Tab");
  await purpose.focus();
  await page.locator("body").click({ position: { x: 1, y: 1 } });
  const after = JSON.parse((await page.locator("#values").textContent())!);
  expect(after).toEqual(before);
  await expect(purpose).toHaveValue(purposeOptions[1]!);
});
