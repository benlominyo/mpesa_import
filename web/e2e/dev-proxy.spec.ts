import { expect, test } from "@playwright/test";

test("refresh through the dev proxy returns 200", async ({ request }) => {
  const r = await request.post("http://127.0.0.1:5173/api/v1/workbook/refresh", {
    headers: { Origin: "http://127.0.0.1:5173" },
  });
  expect(r.status()).toBe(200);
});

test("a foreign Origin through the dev proxy is still refused", async ({ request }) => {
  const r = await request.post("http://127.0.0.1:5173/api/v1/workbook/refresh", {
    headers: { Origin: "http://evil.example" },
  });
  expect(r.status()).toBe(403);
});

test("app shell loads and shows the index status", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("link", { name: "Finance", exact: true })).toBeVisible();
  await expect(page.locator("main#main").getByRole("heading").first()).toBeVisible();
  await expect(page.locator(".status-line")).not.toHaveText("Checking the workbook index…");
});

test("a foreign Host through the dev proxy is refused", async ({ request }) => {
  const r = await request.get("http://127.0.0.1:5173/api/v1/transactions", {
    headers: { Host: "evil.example" },
  });
  expect(r.status()).toBe(403);
});
