import { execFileSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, type APIRequestContext } from "@playwright/test";

export const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
export const E2E_DATA_DIR = path.join(WEB_DIR, ".e2e-data");
export const PYTHON = process.env.FINANCE_PYTHON ?? path.join(WEB_DIR, "..", ".venv", "bin", "python");
export const ORIGIN = "http://127.0.0.1:5173";

/** Swap the synthetic workbook the e2e API reads, then rebuild the index. */
export async function useWorkbook(request: APIRequestContext, fixture: "supported" | "period_alias" | "import_review") {
  execFileSync(PYTHON, [path.join(WEB_DIR, "e2e", "fixtures", "write_workbook.py"), E2E_DATA_DIR, fixture]);
  const r = await request.post(`${ORIGIN}/api/v1/workbook/refresh`, { headers: { Origin: ORIGIN } });
  expect(r.status()).toBe(200);
}

/** Write the synthetic statement PDF and return its path. */
export function makeStatement(): string {
  const out = path.join(E2E_DATA_DIR, "statement.pdf");
  execFileSync(PYTHON, [path.join(WEB_DIR, "e2e", "fixtures", "make_statement.py"), out]);
  return out;
}

/** Change the e2e workbook on disk without refreshing, as an outside edit would. */
export function touchWorkbook() {
  execFileSync(PYTHON, ["-c", [
    "import sys; from openpyxl import load_workbook",
    "p = sys.argv[1]; b = load_workbook(p); b['January']['A101'] = 'Synthetic outside edit'; b.save(p)",
  ].join("\n"), path.join(E2E_DATA_DIR, "synthetic.xlsx")]);
}

export async function sha256(file: string): Promise<string> {
  const { createHash } = await import("node:crypto");
  const { readFile } = await import("node:fs/promises");
  return createHash("sha256").update(await readFile(file)).digest("hex");
}

export const WORKBOOK = path.join(E2E_DATA_DIR, "synthetic.xlsx");
