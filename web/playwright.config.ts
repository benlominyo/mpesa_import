import { defineConfig, devices } from "@playwright/test";
import { E2E_DATA_DIR, PYTHON } from "./e2e/support";

// Not 8765: e2e must never reach a real API the owner has running.
const apiPort = "18765";

export default defineConfig({
  testDir: "e2e",
  fullyParallel: false,
  workers: 1,
  use: { baseURL: "http://127.0.0.1:5173" },
  // PLAYWRIGHT_CHANNEL=chrome uses the installed Chrome where Playwright ships no
  // Chromium build (for example macOS 12). Unset, the bundled Chromium is used.
  projects: [
    { name: "chromium", use: { ...devices["Desktop Chrome"], channel: process.env.PLAYWRIGHT_CHANNEL || undefined } },
  ],
  webServer: [
    {
      command: `"${PYTHON}" e2e/serve_synthetic_api.py "${E2E_DATA_DIR}" --port ${apiPort}`,
      url: `http://127.0.0.1:${apiPort}/api/v1/health`,
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      command: "npm run dev",
      env: { FINANCE_API_PORT: apiPort },
      url: "http://127.0.0.1:5173/",
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
});
