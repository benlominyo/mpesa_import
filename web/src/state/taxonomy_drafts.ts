import type { components } from "../api/types";

type Schemas = components["schemas"];
export type Taxonomy = Schemas["TaxonomyResponse"];
export type NewEntry = Schemas["NewEntry"];
type Node = Schemas["TaxonomyNode"];
type Dimension = NewEntry["dimension"];

const fold = (text: string) => text.trim().toLocaleLowerCase("en");

/** Mirror of the server name rule, for immediate feedback; the server still validates. */
export function validDraftName(name: string): boolean {
  const n = name.trim();
  return n.length > 0 && n.length <= 120 && !/[\u0000-\u001f\u007f-\u009f]/.test(n) && !/^[=+\-@]/.test(n);
}

/** Page-level store of entries the owner invented; they travel with the next write. */
export function createDraftStore() {
  let drafts: NewEntry[] = [];
  const listeners = new Set<() => void>();
  const notify = () => listeners.forEach((fn) => fn());

  function add(dimension: Dimension, displayName: string, parentId: string | null): NewEntry {
    if (!validDraftName(displayName)) throw new RangeError("Invalid display name.");
    const entry: NewEntry = {
      id: `${dimension}-${crypto.randomUUID().replaceAll("-", "")}`,
      dimension,
      display_name: displayName.trim(),
      parent_id: parentId,
    };
    drafts = [...drafts, entry];
    notify();
    return entry;
  }

  function withDrafts(t: Taxonomy): Taxonomy {
    const clone = (n: Node): Node => ({ ...n, children: n.children.map(clone) });
    const tree = t.purpose_tree.map(clone);
    const byId = new Map<string, Node>();
    const index = (n: Node) => {
      byId.set(n.label_id, n);
      n.children.forEach(index);
    };
    tree.forEach(index);
    for (const d of drafts.filter((e) => e.dimension === "purpose")) {
      if (d.parent_id && !byId.has(d.parent_id)) continue; // orphan: parent gone
      const node: Node = { label_id: d.id, display_name: d.display_name, parent_id: d.parent_id, active: true, children: [] };
      byId.set(d.id, node);
      const parent = d.parent_id ? byId.get(d.parent_id) : undefined;
      (parent ? parent.children : tree).push(node);
    }
    const choices = (dimension: Dimension, existing: Schemas["Choice"][]) => [
      ...existing,
      ...drafts.filter((e) => e.dimension === dimension).map((e) => ({ id: e.id, display_name: e.display_name })),
    ];
    return {
      ...t,
      purpose_tree: tree,
      flow_choices: choices("flow", t.flow_choices),
      tag_choices: choices("tag", t.tag_choices),
      merchant_choices: choices("merchant", t.merchant_choices),
    };
  }

  function resolvePurposePath(text: string, t: Taxonomy): string | null {
    const parts = text.split(/[>›]/).map((p) => p.trim());
    if (!parts.every(validDraftName)) return null;
    let parentId: string | null = null;
    let existing: Node[] = t.purpose_tree;
    for (const part of parts) {
      const key = fold(part);
      const sameName = existing.filter((n) => fold(n.display_name) === key);
      const live = sameName.find((n) => n.active);
      if (live) {
        parentId = live.label_id;
        existing = live.children;
        continue;
      }
      if (sameName.length > 0) return null; // inactive: the server would reject the duplicate name
      const draft = drafts.find((d) => d.dimension === "purpose" && d.parent_id === parentId && fold(d.display_name) === key);
      parentId = (draft ?? add("purpose", part, parentId)).id;
      existing = [];
    }
    return parentId;
  }

  /** True when creating this path would add a level under a node that is a leaf today. */
  function purposePathAddsUnderLeaf(text: string, t: Taxonomy): boolean {
    const parts = text.split(/[>›]/).map((p) => p.trim());
    if (!parts.every(validDraftName)) return false;
    let parentId: string | null = null;
    let parent: Node | null = null;
    let existing: Node[] = t.purpose_tree;
    for (const part of parts) {
      const key = fold(part);
      const sameName = existing.filter((n) => fold(n.display_name) === key);
      const live = sameName.find((n) => n.active);
      if (live) {
        parentId = live.label_id;
        parent = live;
        existing = live.children;
        continue;
      }
      if (sameName.length > 0) return false;
      const draft = drafts.find((d) => d.dimension === "purpose" && d.parent_id === parentId && fold(d.display_name) === key);
      if (draft) {
        parentId = draft.id;
        parent = null;
        existing = [];
        continue;
      }
      if (parentId === null) return false;
      const id = parentId;
      return !(parent?.children.some((c) => c.active) || drafts.some((d) => d.parent_id === id));
    }
    return false;
  }

  return {
    purposePathAddsUnderLeaf,
    entries: () => [...drafts],
    add,
    remove(id: string) {
      const gone = new Set([id]);
      for (let grew = true; grew; ) {
        grew = false;
        for (const e of drafts) {
          if (e.parent_id && gone.has(e.parent_id) && !gone.has(e.id)) {
            gone.add(e.id);
            grew = true;
          }
        }
      }
      drafts = drafts.filter((e) => !gone.has(e.id));
      notify();
    },
    /** Replaces all drafts with the server's echo; seeding never duplicates. */
    replace(entries: NewEntry[]) {
      drafts = [...entries];
      notify();
    },
    clear() {
      drafts = [];
      notify();
    },
    withDrafts,
    resolvePurposePath,
    subscribe(fn: () => void) {
      listeners.add(fn);
      return () => void listeners.delete(fn);
    },
  };
}

export type DraftStore = ReturnType<typeof createDraftStore>;
