import { createCombobox, createMultiCombobox, type ComboOption } from "../../components/combobox";
import { validDraftName, type DraftStore, type Taxonomy } from "../../state/taxonomy_drafts";
import { activePurposeLeaves, type ClassificationValues } from "./review_state";

const HELP = {
  purpose: "Required. Why the money moved, such as Groceries or Rent. Type to search. To add a new one, type its name; use > for a sub-category, for example Food > Groceries.",
  flow: "Optional. Flow is how the money moved: an expense, income, a transfer between your own accounts, or a refund.",
  merchant: "Optional. Merchant is the payee or payer. It names who, not the purpose: one shop can sell groceries and household items. Type a new name to add it.",
  tags: "Optional extra context, such as a trip or an event. Choose as many as you like.",
} as const;

const LEAF_RULE = "Choose a category that has no sub-categories, or add the new one at the top level.";
const IN_USE_RULE = "That category is already chosen for a transaction. Choose a different category, or add the new one at the top level.";
const NOTHING_IN_USE: ReadonlySet<string> = new Set();
const BAD_NAME = "Names must be 1–120 characters and cannot start with =, +, - or @.";
const fold = (text: string) => text.trim().toLocaleLowerCase("en");
const lastSegment = (path: string) => path.split(/[>›]/).pop()!;

let formCount = 0;

const choiceOptions = (choices: { id: string; display_name: string }[]): ComboOption[] =>
  choices.map((c) => ({ id: c.id, text: c.display_name }));

/**
 * Purpose, Flow, Merchant and Tags as comboboxes. The controls are built once
 * and never replaced, so focus and the chosen values survive re-renders. With
 * `drafts`, the owner can type a new entry; it is staged in the shared store.
 */
export function createClassificationForm(
  taxonomy: () => Taxonomy,
  initial: ClassificationValues,
  onChange?: (values: ClassificationValues) => void,
  // purposeInUse(own): Purpose IDs chosen by the page's other forms, given this form's own; no level may be added under them.
  options: { drafts?: DraftStore; purposeInUse?: (own: string | null) => ReadonlySet<string> } = {},
) {
  const { drafts, purposeInUse } = options;
  const prefix = `classification-${++formCount}`;
  const element = document.createElement("fieldset");
  element.className = "classification-form";
  const legend = document.createElement("legend");
  legend.textContent = "Classification";
  element.append(legend);

  const current = () => (drafts ? drafts.withDrafts(taxonomy()) : taxonomy());
  const purposeOptions = (): ComboOption[] => activePurposeLeaves(current().purpose_tree).map((l) => ({ id: l.id, text: l.path }));
  const flowOptions = () => choiceOptions(current().flow_choices);
  const merchantOptions = () => choiceOptions(current().merchant_choices);
  const tagOptions = () => choiceOptions(current().tag_choices);

  let duplicate = initial.duplicate;
  const notices = new Map<string, HTMLElement>();
  const refuse = (name: string, message: string) => {
    notices.get(name)!.textContent = message;
    return null;
  };
  const emit = () => {
    for (const n of notices.values()) n.textContent = "";
    onChange?.(values());
  };
  const draftCreate = (dimension: "flow" | "merchant" | "tag") => (text: string) =>
    drafts && validDraftName(text) ? drafts.add(dimension, text, null).id : refuse(dimension === "tag" ? "tags" : dimension, BAD_NAME);
  const createPurpose = (text: string) => {
    if (!drafts) return null;
    if (drafts.purposePathAddsUnderLeaf(text, taxonomy(), purposeInUse?.(purpose.value()) ?? NOTHING_IN_USE)) return refuse("purpose", IN_USE_RULE);
    const id = drafts.resolvePurposePath(text, taxonomy());
    if (id === null) return refuse("purpose", BAD_NAME);
    // A path naming an existing parent resolves to a non-leaf: never commit it.
    return purposeOptions().some((o) => o.id === id) ? id : refuse("purpose", LEAF_RULE);
  };
  const common = { allowCreate: !!drafts, onChange: emit };

  const purpose = createCombobox({
    ...common, id: `${prefix}-purpose`, label: "Purpose (required)", help: HELP.purpose, required: true,
    options: purposeOptions, onCreate: createPurpose,
    // "Groceries" names the existing "Food › Groceries": offer that leaf, not a second Groceries.
    createBlocked: (text) => purposeOptions().some((o) => fold(lastSegment(o.text)) === fold(text)),
  });
  const flow = createCombobox({
    ...common, id: `${prefix}-flow`, label: "Flow (optional)", help: HELP.flow, options: flowOptions, onCreate: draftCreate("flow"),
  });
  const merchant = createCombobox({
    ...common, id: `${prefix}-merchant`, label: "Merchant (optional)", help: HELP.merchant, options: merchantOptions, onCreate: draftCreate("merchant"),
  });
  const tags = createMultiCombobox({
    ...common, id: `${prefix}-tags`, label: "Tags (optional)", help: HELP.tags, options: tagOptions, onCreate: draftCreate("tag"),
  });

  for (const [name, combo] of [["purpose", purpose], ["flow", flow], ["merchant", merchant], ["tags", tags]] as const) {
    const wrapper = document.createElement("div");
    wrapper.className = "field";
    wrapper.dataset.field = name;
    const notice = document.createElement("p");
    notice.className = "help-text";
    notice.setAttribute("role", "status");
    notices.set(name, notice);
    wrapper.append(combo.element, notice);
    element.append(wrapper);
  }
  // With nothing to choose and nothing creatable, Tags is left out of view.
  element.querySelector<HTMLElement>('[data-field="tags"]')!.hidden = !drafts && tagOptions().length === 0;

  const values = (): ClassificationValues => ({
    purposeLeafId: purpose.value(),
    flowId: flow.value(),
    tagIds: tags.value(),
    merchantId: merchant.value(),
    duplicate,
  });

  const setValues = (next: ClassificationValues) => {
    // An ID no longer offered (inactive, nested or removed) falls back to unset.
    const offered = (opts: ComboOption[], id: string | null) => (id !== null && opts.some((o) => o.id === id) ? id : null);
    purpose.setValue(offered(purposeOptions(), next.purposeLeafId));
    flow.setValue(offered(flowOptions(), next.flowId));
    merchant.setValue(offered(merchantOptions(), next.merchantId));
    const tagIds = tagOptions().map((o) => o.id);
    tags.setValue(next.tagIds.filter((id) => tagIds.includes(id)));
    duplicate = next.duplicate;
  };
  setValues(initial);

  return { element, values, setValues };
}

export type ClassificationForm = ReturnType<typeof createClassificationForm>;
