export type ChipKind = "approved" | "pending" | "suggested" | "duplicate" | "attention" | "done";

const GLYPHS: Partial<Record<ChipKind, string>> = { approved: "✓", done: "✓", attention: "!" };

/** A state label that never relies on color alone: the text always says the state. */
export function createStatusChip(kind: ChipKind, text: string): HTMLSpanElement {
  const chip = document.createElement("span");
  chip.className = "status-chip";
  chip.dataset.kind = kind;
  const glyph = GLYPHS[kind];
  if (glyph) {
    const mark = document.createElement("span");
    mark.setAttribute("aria-hidden", "true");
    mark.textContent = glyph;
    chip.append(mark);
  }
  chip.append(document.createTextNode(text));
  return chip;
}
