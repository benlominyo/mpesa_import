import { describe, expect, it, vi } from "vitest";
import type { ApiClient } from "../src/api/client";
import { createStartPage } from "../src/features/start/start_page";
import { appStore } from "../src/state/app_state";

const flush = () => new Promise((r) => setTimeout(r, 0));
const client = { labelGroups: vi.fn(async () => ({ items: [], page: 1, page_size: 1, total: 0, unidentified_count: 0, source_fingerprint: "s", taxonomy_fingerprint: "t" })) } as unknown as ApiClient;

describe("get started page", () => {
  it("shows the API error inside step 1", async () => {
    appStore.set({ status: null, statusError: "The local API could not be reached." });
    const page = createStartPage({ client, refresh: async () => undefined });
    document.body.replaceChildren(page.element);
    await page.load();
    const message = page.element.querySelector<HTMLElement>(".start-step [role='status']")!;
    expect(message.textContent).toBe("The local API could not be reached.");
    expect(message.dataset.tone).toBe("warn");
  });

  it("keeps focus on the step 1 button after Refresh", async () => {
    appStore.set({ status: null, statusError: null });
    const refresh = vi.fn(async () => {
      appStore.set({ status: { ready: true, fingerprint: "f", taxonomy_fingerprint: "t", transaction_count: 0, cache_status: "current" }, statusError: null });
    });
    const page = createStartPage({ client, refresh });
    document.body.replaceChildren(page.element);
    await page.load();
    const button = () => page.element.querySelector<HTMLButtonElement>(".start-step button")!;
    button().focus();
    button().click();
    await flush(); await flush(); await flush();
    expect(page.element.querySelector(".start-step")!.textContent).toContain("Done");
    expect(document.activeElement).toBe(button());
    expect(button().disabled).toBe(false);
  });
});
