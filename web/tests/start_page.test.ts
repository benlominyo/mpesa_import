import { describe, expect, it, vi } from "vitest";
import type { ApiClient } from "../src/api/client";
import { createStartPage } from "../src/features/start/start_page";
import { appStore } from "../src/state/app_state";

const flush = () => new Promise((r) => setTimeout(r, 0));
const client = { labelGroups: vi.fn(async () => ({ items: [], page: 1, page_size: 1, total: 0, unidentified_count: 0, source_fingerprint: "s", taxonomy_fingerprint: "t" })) } as unknown as ApiClient;

describe("get started page", () => {
  it("shows the API error in a status line above the list", async () => {
    appStore.set({ status: null, statusError: "The local API could not be reached." });
    const page = createStartPage({ client, refresh: async () => undefined });
    document.body.replaceChildren(page.element);
    await page.load();
    const message = page.element.querySelector<HTMLElement>("p.form-status[role='status']")!;
    expect(message.textContent).toBe("The local API could not be reached.");
    expect(message.dataset.tone).toBe("warn");
    expect(message.closest("ol")).toBeNull();
    expect(message.nextElementSibling).toBe(page.element.querySelector("ol.start-steps"));
  });

  it("uses the three-step lede and locks later steps behind step 1", async () => {
    appStore.set({ status: null, statusError: null });
    const page = createStartPage({ client, refresh: async () => undefined });
    document.body.replaceChildren(page.element);
    await page.load();
    expect(page.element.querySelector(".lede")!.textContent).toBe("Three steps from an empty workbook to a readable month.");
    const steps = [...page.element.querySelectorAll(".start-step")];
    expect(steps).toHaveLength(3);
    expect(steps[1]!.textContent).toContain("Do step 1 first");
    expect(steps[2]!.textContent).toContain("Do step 1 first");
  });

  it("never tells step 1 to wait for step 1", async () => {
    appStore.set({ status: null, statusError: "The local API could not be reached." });
    const page = createStartPage({ client, refresh: async () => undefined });
    document.body.replaceChildren(page.element);
    await page.load();
    const first = page.element.querySelector(".start-step")!;
    expect(first.textContent).not.toContain("Do step 1 first");
    expect(first.textContent).toContain("Waiting for the workbook");
  });

  it("puts Refresh below the list and keeps focus on it after Refresh", async () => {
    appStore.set({ status: null, statusError: null });
    const refresh = vi.fn(async () => {
      appStore.set({ status: { ready: true, fingerprint: "f", taxonomy_fingerprint: "t", transaction_count: 40, cache_status: "current" }, statusError: null });
    });
    const page = createStartPage({ client, refresh });
    document.body.replaceChildren(page.element);
    await page.load();
    const block = page.element.querySelector<HTMLElement>(".start-refresh")!;
    expect(block.textContent).toContain("Edited the workbook in Excel? Refresh so the app reads your changes.");
    expect(block.closest("ol")).toBeNull();
    expect(page.element.querySelector("ol.start-steps")!.querySelector("button")).toBeNull();
    const button = () => block.querySelector<HTMLButtonElement>("button")!;
    expect(button().textContent).toBe("Refresh from workbook");
    expect(button().className).toContain("secondary");
    button().focus();
    button().click();
    await flush(); await flush(); await flush();
    expect(page.element.querySelector(".start-step")!.textContent).toContain("Done");
    expect(document.activeElement).toBe(button());
    expect(button().disabled).toBe(false);
  });
});
