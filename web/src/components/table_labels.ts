/** Copy each column header onto its body cells as data-label, so narrow screens can show it beside the value. */
export function labelCells(table: HTMLTableElement): void {
  const headers = [...(table.tHead?.rows[0]?.cells ?? [])].map((th) => th.textContent ?? "");
  for (const body of table.tBodies) {
    for (const row of body.rows) {
      [...row.cells].forEach((cell, index) => { if (headers[index]) cell.dataset.label = headers[index]; });
    }
  }
}
