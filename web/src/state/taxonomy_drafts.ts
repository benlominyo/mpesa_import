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

/**
 * The Purpose IDs that block a new level, as seen by one form: every form's
 * value on the page minus one copy of that form's own. A row may add a level
 * under its own Purpose (it then moves to the new leaf) unless another form
 * holds the same Purpose.
 */
export function purposesHeldByOthers(all: readonly (string | null)[], own: string | null): Set<string> {
  const rest = [...all];
  const at = own === null ? -1 : rest.indexOf(own);
  if (at >= 0) rest.splice(at, 1);
  return new Set(rest.filter((id): id is string => id !== null));
}

/** Page-level store of entries the owner invented; they travel with the next write. */
export function createDraftStore() {
  let drafts: NewEntry[] = [];
  // IDs the owner removed; only these are cleared from choices. A written entry keeps its draft-shaped ID.
  const removed = new Set<string>();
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

  /**
   * True when creating this path would add a level under a Purpose in `inUse`
   * (chosen by another form on the page, see purposesHeldByOthers); that
   * choice would stop being a leaf. A leaf with labels in the workbook is left
   * to the server (parent_has_labels).
   */
  function purposePathAddsUnderLeaf(text: string, t: Taxonomy, inUse: ReadonlySet<string>): boolean {
    const parts = text.split(/[>›]/).map((p) => p.trim());
    if (!parts.every(validDraftName)) return false;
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
      if (sameName.length > 0) return false;
      const draft = drafts.find((d) => d.dimension === "purpose" && d.parent_id === parentId && fold(d.display_name) === key);
      if (draft) {
        parentId = draft.id;
        existing = [];
        continue;
      }
      return parentId !== null && inUse.has(parentId);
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
      gone.forEach((g) => removed.add(g));
      notify();
    },
    /** The drafts these IDs name, plus the draft Purposes above them. Only these are worth saving. */
    usedBy(ids: Iterable<string | null>): NewEntry[] {
      const byId = new Map(drafts.map((e) => [e.id, e]));
      const used = new Set<string>();
      for (const start of ids) {
        for (let e = byId.get(start ?? ""); e && !used.has(e.id); e = byId.get(e.parent_id ?? "")) used.add(e.id);
      }
      return drafts.filter((e) => used.has(e.id));
    },
    wasRemoved: (id: string) => removed.has(id),
    /**
     * Drops the drafts whose IDs the taxonomy now holds (they were written). No
     * cascade: a pending child of a written parent stays valid under the real node.
     */
    dropHeld(t: Taxonomy) {
      const held = new Set([...t.flow_choices, ...t.tag_choices, ...t.merchant_choices].map((c) => c.id));
      const walk = (n: Node) => {
        held.add(n.label_id);
        n.children.forEach(walk);
      };
      t.purpose_tree.forEach(walk);
      const kept = drafts.filter((e) => !held.has(e.id));
      if (kept.length === drafts.length) return;
      drafts = kept;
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
