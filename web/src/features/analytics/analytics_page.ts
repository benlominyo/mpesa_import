import { ApiProblem, apiClient, type ApiClient } from "../../api/client";
import { createPageHeader } from "../../components/page_header";
import type { components } from "../../api/types";
import { labelCells, scrollRegion } from "../../components/table_labels";
import { formatKes } from "../../format/money";

type Taxonomy = components["schemas"]["TaxonomyResponse"];
type Node = components["schemas"]["TaxonomyNode"];
type Analytics = components["schemas"]["MonthlyAnalytics"];
type Trends = components["schemas"]["TrendsResponse"];

const FLOW_MEANINGS = [
  ["flow_expense", "Flow that means an expense"],
  ["flow_income", "Flow that means income"],
  ["flow_transfer", "Flow that means a transfer"],
  ["flow_refund", "Flow that means a refund"],
] as const;

type FlowParam = (typeof FLOW_MEANINGS)[number][0];

function el<K extends keyof HTMLElementTagNameMap>(tag: K, className?: string, text?: string) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

/** Every active Purpose node (not only leaves), labelled by path. */
function purposeNodes(tree: Node[]): { id: string; path: string }[] {
  const out: { id: string; path: string }[] = [];
  const walk = (node: Node, names: string[], seen: Set<string>) => {
    if (!node.active || seen.has(node.label_id)) return;
    const path = [...names, node.display_name];
    out.push({ id: node.label_id, path: path.join(" › ") });
    for (const child of node.children) walk(child, path, new Set(seen).add(node.label_id));
  };
  for (const root of tree) walk(root, [], new Set());
  return out;
}

const percent = (share: number | null) => (share === null ? "not available" : `${(share * 100).toFixed(1)}%`);

function labelled(id: string, text: string, control: HTMLElement, help?: string) {
  const wrap = el("div", "field");
  const label = el("label", undefined, text);
  label.htmlFor = id;
  control.id = id;
  wrap.append(label, control);
  if (help) {
    const p = el("p", "help-text", help);
    p.id = `${id}-help`;
    control.setAttribute("aria-describedby", p.id);
    wrap.append(p);
  }
  return wrap;
}

/** A captioned table that scrolls in its own region and labels cells for narrow screens. */
function dataTable(className: string, caption: string, headers: string[], rows: string[][], amountColumns: Set<number>) {
  const table = el("table", `ledger-table responsive ${className}`);
  table.createCaption().textContent = caption;
  const head = table.createTHead().insertRow();
  headers.forEach((name, index) => {
    const th = el("th", amountColumns.has(index) ? "amount" : undefined, name);
    th.scope = "col";
    head.append(th);
  });
  const body = table.createTBody();
  for (const values of rows) {
    const tr = body.insertRow();
    values.forEach((text, index) => {
      const cell = tr.insertCell();
      cell.textContent = text;
      if (amountColumns.has(index)) cell.className = "amount";
    });
  }
  labelCells(table);
  return scrollRegion(table);
}

const kesOrDash = (minor: number | null) => (minor === null ? "—" : formatKes(minor));

/** Trends and unusual expenses: the same Python code the R dashboard uses, so both agree. */
function renderTrends(t: Trends) {
  const section = el("section", "trends");
  section.append(el("h3", undefined, "Trends"));
  if (!t.months.length) section.append(el("p", "suppressed", "No ledger months yet."));
  else section.append(dataTable("trends-table", "Monthly trends",
    ["Month", "Income", "Expenses", "Net", "Savings rate", "3-month average expense", "Change from last month"],
    t.months.map((m) => [m.period, formatKes(m.income_minor), formatKes(m.expense_minor), formatKes(m.net_minor),
      m.savings_rate === null ? "—" : percent(m.savings_rate), kesOrDash(m.expense_3mo_avg_minor),
      kesOrDash(m.expense_mom_change_minor)]),
    new Set([1, 2, 3, 5, 6])));
  section.append(el("h3", undefined, "Unusual expenses"));
  section.append(el("p", "help-text", "Expenses far above their month's typical expense (robust z-score over 3.5; months with fewer than 5 expenses are skipped)."));
  if (!t.unusual.length) section.append(el("p", undefined, "No unusual expenses."));
  else section.append(dataTable("unusual-table", "Unusual expenses",
    ["Month", "Description", "Expense", "Score"],
    t.unusual.map((u) => [u.period, u.description, formatKes(u.expense_minor), u.robust_z.toFixed(1)]),
    new Set([2, 3])));
  return section;
}

/** Monthly totals, food share and trends from the API. Only unusual expenses name individual rows. */
export function createAnalyticsPage(client: Pick<ApiClient, "taxonomy" | "monthlyAnalytics" | "trends"> = apiClient) {
  const element = el("section", "analytics-page");
  element.setAttribute("aria-labelledby", "analytics-heading");
  const heading = createPageHeader({ id: "analytics-heading", title: "Analytics", lede: "Totals for a month and where the money went." });

  const form = el("form", "analytics-form");
  const period = el("input");
  period.type = "month";
  period.name = "period";
  period.required = true;
  const now = new Date();
  period.value = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
  const foodRoot = el("select");
  foodRoot.name = "food_root_id";
  const flows = new Map<FlowParam, HTMLSelectElement>();
  const show = el("button", "button", "Show analytics");
  show.type = "submit";

  form.append(
    labelled("analytics-period", "Month", period),
    labelled("analytics-food", "Purpose group that counts as Food", foodRoot,
      "Food share counts expenses under this Purpose and its active sub-Purposes. Without it, food share is not shown."),
  );
  for (const [name, text] of FLOW_MEANINGS) {
    const select = el("select");
    select.name = name;
    flows.set(name, select);
    form.append(labelled(`analytics-${name}`, text, select));
  }
  const flowHelp = el("p", "help-text", "Each Flow can stand for only one meaning. All four are needed for a food share.");
  form.append(flowHelp, show);

  const state = el("p", "load-state");
  state.setAttribute("role", "status");
  const results = el("div", "analytics-results");
  const trendsArea = el("div", "analytics-trends");
  element.append(heading, form, state, results, trendsArea);

  // A Flow chosen for one meaning is disabled in the other three pickers.
  const syncFlows = () => {
    const taken = new Map([...flows].map(([name, s]) => [s.value, name]));
    for (const [name, select] of flows) {
      for (const option of select.options) {
        const owner = taken.get(option.value);
        option.disabled = option.value !== "" && owner !== undefined && owner !== name;
      }
    }
  };
  form.addEventListener("change", syncFlows);

  const render = (a: Analytics) => {
    const totals = el("dl", "counts");
    for (const [term, value] of [
      ["Income", formatKes(a.income_minor)], ["Expenses", formatKes(a.expense_minor)],
      ["Transactions", String(a.transaction_count)], ["With an approved Purpose", String(a.classified_count)],
      ["Without an approved Purpose", String(a.unclassified_count)],
    ]) totals.append(el("dt", undefined, term), el("dd", "amount", value));

    const food = el("section", "food-share");
    food.append(el("h3", undefined, "Food share"));
    const share = a.food_share;
    if (!share || share.suppressed_reason) {
      food.append(el("p", "suppressed", share?.suppressed_reason ?? "Food share is not available for this month."));
    } else {
      food.append(
        el("p", undefined, `${percent(share.gross_amount_share)} of expense amount, ${percent(share.gross_count_share)} of expense rows.`),
        el("p", undefined, `Among rows with an approved Purpose: ${percent(share.classified_only_amount_share)} of amount.`),
        el("p", "help-text", `Denominator: rows with an approved Purpose cover ${percent(share.purpose_coverage_amount)} of expense amount and ${percent(share.purpose_coverage_count)} of expense rows.`),
      );
    }

    const clusters = el("section", "clusters");
    clusters.append(el("h3", undefined, "Exploratory groups (provisional)"));
    clusters.append(el("p", undefined, a.clusters.suppressed_reason
      ? `Not shown: ${a.clusters.suppressed_reason}`
      : `${a.clusters.cluster_count} provisional groups of similar spending. These are hints, not categories.`));

    results.replaceChildren(el("h3", undefined, `Totals for ${a.period}`), totals, food, clusters);
  };

  const run = async () => {
    void loadTrends();
    state.textContent = "Loading analytics…";
    state.dataset.tone = "muted";
    const value = (s: HTMLSelectElement) => s.value || undefined;
    try {
      const result = await client.monthlyAnalytics({
        period: period.value,
        food_root_id: value(foodRoot),
        flow_expense: value(flows.get("flow_expense")!),
        flow_income: value(flows.get("flow_income")!),
        flow_transfer: value(flows.get("flow_transfer")!),
        flow_refund: value(flows.get("flow_refund")!),
      });
      render(result);
      state.textContent = "";
    } catch (error) {
      state.textContent = error instanceof ApiProblem ? error.message : "The local API could not be reached.";
      state.dataset.tone = "warn";
    }
  };

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    void run();
  });

  const loadTrends = async () => {
    try {
      trendsArea.replaceChildren(renderTrends(await client.trends()));
    } catch (error) {
      trendsArea.replaceChildren(el("p", "suppressed",
        error instanceof ApiProblem ? error.message : "Trends could not be loaded."));
    }
  };

  const load = async () => {
    void loadTrends();
    try {
      const taxonomy: Taxonomy = await client.taxonomy();
      foodRoot.replaceChildren(new Option("Not chosen", ""));
      for (const node of purposeNodes(taxonomy.purpose_tree)) foodRoot.append(new Option(node.path, node.id));
      for (const select of flows.values()) {
        select.replaceChildren(new Option("Not chosen", ""));
        for (const choice of taxonomy.flow_choices) select.append(new Option(choice.display_name, choice.id));
      }
      syncFlows();
    } catch (error) {
      state.textContent = error instanceof ApiProblem ? error.message : "The local API could not be reached.";
      state.dataset.tone = "warn";
    }
  };

  return { element, load, show: run };
}
