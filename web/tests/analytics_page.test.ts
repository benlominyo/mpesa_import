import { describe, expect, test, vi } from "vitest";
import type { components } from "../src/api/types";
import { createAnalyticsPage } from "../src/features/analytics/analytics_page";

type Taxonomy = components["schemas"]["TaxonomyResponse"];
type Analytics = components["schemas"]["MonthlyAnalytics"];

const taxonomy: Taxonomy = {
  purpose_tree: [{
    label_id: "household", display_name: "Household", parent_id: null, active: true,
    children: [{ label_id: "food", display_name: "Food", parent_id: "household", active: true, children: [] }],
  }],
  flow_choices: [
    { id: "f_out", display_name: "Outflow" }, { id: "f_in", display_name: "Money in" },
    { id: "f_move", display_name: "Moved" }, { id: "f_back", display_name: "Returned" },
  ],
  tag_choices: [], merchant_choices: [], taxonomy_fingerprint: "tf",
};

const suppressed: Analytics = {
  period: "2026-01", income_minor: 100000, expense_minor: 12550, transaction_count: 3, classified_count: 1,
  unclassified_count: 2,
  food_share: {
    gross_amount_share: null, gross_count_share: null, classified_only_amount_share: null,
    purpose_coverage_count: 0, purpose_coverage_amount: 0,
    suppressed_reason: "Mapping required: choose an active Purpose root for Food.",
  },
  clusters: { provisional: true, cluster_count: 0, suppressed_reason: "Too few rows." },
};

function setup(result: Analytics = suppressed) {
  const client = {
    taxonomy: vi.fn(async () => taxonomy),
    monthlyAnalytics: vi.fn(async () => result),
  };
  const page = createAnalyticsPage(client);
  document.body.replaceChildren(page.element);
  return { client, page, el: page.element };
}

const sel = (root: HTMLElement, name: string) => root.querySelector<HTMLSelectElement>(`select[name="${name}"]`)!;

describe("analytics page", () => {
  test("no mapping shows the server's mapping-required reason", async () => {
    const { client, page, el } = setup();
    await page.load();
    await page.show();
    expect(client.monthlyAnalytics).toHaveBeenCalledWith(expect.objectContaining({
      food_root_id: undefined, flow_expense: undefined, flow_income: undefined, flow_transfer: undefined, flow_refund: undefined,
    }));
    expect(el.textContent).toContain("Mapping required: choose an active Purpose root for Food.");
    expect(el.textContent).not.toMatch(/Food share: \d/);
    expect(el.textContent).toContain("provisional");
  });

  test("the chosen mapping is sent", async () => {
    const { client, page, el } = setup();
    await page.load();
    sel(el, "food_root_id").value = "food";
    for (const [name, value] of [["flow_expense", "f_out"], ["flow_income", "f_in"], ["flow_transfer", "f_move"], ["flow_refund", "f_back"]]) {
      const s = sel(el, name!);
      s.value = value!;
      s.dispatchEvent(new Event("change", { bubbles: true }));
    }
    await page.show();
    expect(client.monthlyAnalytics).toHaveBeenLastCalledWith(expect.objectContaining({
      food_root_id: "food", flow_expense: "f_out", flow_income: "f_in", flow_transfer: "f_move", flow_refund: "f_back",
    }));
  });

  test("one Flow cannot be chosen for two meanings", async () => {
    const { page, el } = setup();
    await page.load();
    const expense = sel(el, "flow_expense");
    expense.value = "f_out";
    expense.dispatchEvent(new Event("change", { bubbles: true }));
    const income = sel(el, "flow_income");
    const option = [...income.options].find((o) => o.value === "f_out")!;
    expect(option.disabled).toBe(true);
    expect([...expense.options].find((o) => o.value === "f_out")!.disabled).toBe(false);
    expense.value = "";
    expense.dispatchEvent(new Event("change", { bubbles: true }));
    expect(option.disabled).toBe(false);
  });

  test("page renders no description or row-level amount", async () => {
    const { page, el } = setup({ ...suppressed, description: "SECRET-ROW" } as Analytics);
    await page.load();
    await page.show();
    expect(el.textContent).not.toContain("SECRET-ROW");
    expect(el.querySelector("table")).toBeNull();
    expect(el.textContent).toContain("125.50");
  });

  test("an unsuppressed food share shows its denominator", async () => {
    const { page, el } = setup({
      ...suppressed,
      food_share: {
        gross_amount_share: 0.25, gross_count_share: 0.5, classified_only_amount_share: 0.4,
        purpose_coverage_count: 0.5, purpose_coverage_amount: 0.625, suppressed_reason: null,
      },
    });
    await page.load();
    await page.show();
    expect(el.textContent).toContain("25.0% of expense amount");
    expect(el.textContent).toMatch(/approved Purpose.*62\.5%/);
  });
});
