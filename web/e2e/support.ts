import { execFileSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, type APIRequestContext } from "@playwright/test";

export const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
export const E2E_DATA_DIR = path.join(WEB_DIR, ".e2e-data");
export const PYTHON = process.env.FINANCE_PYTHON ?? path.join(WEB_DIR, "..", ".venv", "bin", "python");
export const ORIGIN = "http://127.0.0.1:5173";

/** Swap the synthetic workbook the e2e API reads, then rebuild the index. */
export async function useWorkbook(request: APIRequestContext, fixture: "supported" | "period_alias") {
  execFileSync(PYTHON, [path.join(WEB_DIR, "e2e", "fixtures", "write_workbook.py"), E2E_DATA_DIR, fixture]);
  const r = await request.post(`${ORIGIN}/api/v1/workbook/refresh`, { headers: { Origin: ORIGIN } });
  expect(r.status()).toBe(200);
}
