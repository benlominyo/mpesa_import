import type { components } from "../../api/types";

type Node = components["schemas"]["TaxonomyNode"];
export type AssignmentDecision = components["schemas"]["AssignmentDecision"];

export type DuplicateChoice = "import" | "skip";

/** What the owner has chosen for one row. Unset fields are null, never omitted. */
export interface ClassificationValues {
  purposeLeafId: string | null;
  flowId: string | null;
  tagIds: string[];
  merchantId: string | null;
  duplicate: DuplicateChoice | null;
}

export interface PurposeLeaf {
  id: string;
  path: string;
}

/**
 * Active Purpose leaves, labelled by their full path. A leaf is an active node
 * with no active children, the same rule the server's validation applies.
 */
export function activePurposeLeaves(tree: Node[]): PurposeLeaf[] {
  const leaves: PurposeLeaf[] = [];
  const walk = (node: Node, names: string[], seen: Set<string>) => {
    if (!node.active || seen.has(node.label_id)) return;
    const path = [...names, node.display_name];
    const children = node.children.filter((child) => child.active);
    if (children.length === 0) leaves.push({ id: node.label_id, path: path.join(" › ") });
    const next = new Set(seen).add(node.label_id);
    for (const child of children) walk(child, path, next);
  };
  for (const root of tree) walk(root, [], new Set());
  return leaves;
}

export function buildImportDecision(rowId: string, values: ClassificationValues, approved: boolean, leftOut = false): AssignmentDecision {
  return {
    transaction_id: rowId,
    purpose_leaf_id: values.purposeLeafId,
    flow_id: values.flowId,
    tag_ids: [...values.tagIds],
    merchant_id: values.merchantId,
    owner_approved: approved && !leftOut,
    duplicate_decision: leftOut ? null : values.duplicate,
    left_out: leftOut,
  };
}
