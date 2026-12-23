/** Copy each column header onto its body cells as data-label, so narrow screens can show it beside the value. */
export function labelCells(table: HTMLTableElement): void {
  const headers = [...(table.tHead?.rows[0]?.cells ?? [])].map((th) => th.textContent ?? "");
  for (const body of table.tBodies) {
    for (const row of body.rows) {
      [...row.cells].forEach((cell, index) => { if (headers[index]) cell.dataset.label = headers[index]; });
    }
  }
}

/**
 * Wide tables scroll inside their own region instead of the page scrolling sideways.
 * The region is focusable so keyboard users can scroll it, and named by the table caption.
 */
export function scrollRegion(table: HTMLTableElement): HTMLDivElement {
  const region = document.createElement("div");
  region.className = "table-scroll";
  region.setAttribute("role", "region");
  region.setAttribute("aria-label", table.caption?.textContent || "Table");
  region.tabIndex = 0;
  region.append(table);
  return region;
}
