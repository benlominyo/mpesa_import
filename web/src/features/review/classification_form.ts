import type { components } from "../../api/types";
import { activePurposeLeaves, type ClassificationValues } from "./review_state";

type Taxonomy = components["schemas"]["TaxonomyResponse"];

const HELP = {
  purpose: "Required. Purpose is why the money was spent or received, for example Groceries or Rent. Only active leaves can be chosen.",
  flow: "Optional. Flow is how the money moved: an expense, income, a transfer between your own accounts, or a refund.",
  merchant: "Optional. Merchant is the payee or payer. It names who, not the purpose: one shop can sell groceries and household items.",
  tags: "Optional extra context, such as a trip or an event. Hold Ctrl or Cmd to choose more than one.",
} as const;

let formCount = 0;

interface Option {
  id: string;
  text: string;
}

function field(form: HTMLElement, prefix: string, name: keyof typeof HELP, label: string, options: Option[], empty: string | null, compact: boolean, multiple = false) {
  const wrapper = document.createElement("div");
  wrapper.className = "field";
  const select = document.createElement("select");
  select.id = `${prefix}-${name}`;
  select.name = name;
  select.multiple = multiple;
  if (name === "purpose") select.required = true;
  const labelEl = document.createElement("label");
  labelEl.htmlFor = select.id;
  labelEl.textContent = label;
  const help = document.createElement("p");
  help.id = `${select.id}-help`;
  // Compact forms keep the help for screen readers but hide it on screen.
  help.className = compact ? "help-text visually-hidden" : "help-text";
  help.textContent = HELP[name];
  select.setAttribute("aria-describedby", help.id);
  if (empty !== null) select.append(new Option(empty, ""));
  for (const option of options) select.append(new Option(option.text, option.id));
  if (multiple) select.size = Math.min(Math.max(options.length, 2), 5);
  // A field with nothing to choose (no Tags defined) is left out of view.
  wrapper.hidden = empty === null && options.length === 0;
  wrapper.append(labelEl, select, help);
  form.append(wrapper);
  return select;
}

const single = (select: HTMLSelectElement) => (select.value === "" ? null : select.value);

/**
 * Purpose, Flow, Merchant and Tags as native selects. The controls are built
 * once and never replaced, so focus and the chosen values survive re-renders.
 */
export function createClassificationForm(
  taxonomy: Taxonomy,
  initial: ClassificationValues,
  onChange?: (values: ClassificationValues) => void,
  options: { compactHelp?: boolean } = {},
) {
  const compact = options.compactHelp ?? false;
  const prefix = `classification-${++formCount}`;
  const element = document.createElement("fieldset");
  element.className = "classification-form";
  const legend = document.createElement("legend");
  legend.textContent = "Classification";
  element.append(legend);

  const purpose = field(element, prefix, "purpose", "Purpose (required)",
    activePurposeLeaves(taxonomy.purpose_tree).map((leaf) => ({ id: leaf.id, text: leaf.path })), "Choose a Purpose", compact);
  const flow = field(element, prefix, "flow", "Flow (optional)",
    taxonomy.flow_choices.map((c) => ({ id: c.id, text: c.display_name })), "No Flow", compact);
  const merchant = field(element, prefix, "merchant", "Merchant (optional)",
    taxonomy.merchant_choices.map((c) => ({ id: c.id, text: c.display_name })), "No Merchant", compact);
  const tags = field(element, prefix, "tags", "Tags (optional)",
    taxonomy.tag_choices.map((c) => ({ id: c.id, text: c.display_name })), null, compact, true);

  let duplicate = initial.duplicate;
  const values = (): ClassificationValues => ({
    purposeLeafId: single(purpose),
    flowId: single(flow),
    tagIds: [...tags.selectedOptions].map((o) => o.value),
    merchantId: single(merchant),
    duplicate,
  });

  const setValues = (next: ClassificationValues) => {
    // An ID no longer offered (inactive or nested) falls back to unset.
    purpose.value = next.purposeLeafId ?? "";
    if (purpose.value !== (next.purposeLeafId ?? "")) purpose.value = "";
    flow.value = next.flowId ?? "";
    if (flow.value !== (next.flowId ?? "")) flow.value = "";
    merchant.value = next.merchantId ?? "";
    if (merchant.value !== (next.merchantId ?? "")) merchant.value = "";
    for (const option of tags.options) option.selected = next.tagIds.includes(option.value);
    duplicate = next.duplicate;
  };
  setValues(initial);

  element.addEventListener("change", () => onChange?.(values()));
  return { element, values, setValues };
}

export type ClassificationForm = ReturnType<typeof createClassificationForm>;
