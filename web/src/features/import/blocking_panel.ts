import type { components } from "../../api/types";

type Blocker = components["schemas"]["PreviewBlocker"];

const MAX_SHOWN = 50;

/** Lists what keeps Apply off. Rows get a jump button; preview-wide reasons are plain lines. */
export function renderBlockingPanel(blockers: Blocker[], describe: (transactionId: string) => string, onJump: (transactionId: string) => void): HTMLElement {
  const panel = document.createElement("section");
  panel.className = "blocking-panel";
  const heading = document.createElement("h3");
  heading.textContent = `Blocking Apply (${blockers.length})`;
  const list = document.createElement("ul");
  for (const blocker of blockers.slice(0, MAX_SHOWN)) {
    const item = document.createElement("li");
    const id = blocker.transaction_id;
    item.append(id ? `${describe(id)}: ${blocker.message} ` : `${blocker.message} `);
    if (id) {
      const jump = document.createElement("button");
      jump.type = "button";
      jump.textContent = "Show row";
      jump.addEventListener("click", () => onJump(id));
      item.append(jump);
    }
    list.append(item);
  }
  panel.append(heading, list);
  if (blockers.length > MAX_SHOWN) {
    const more = document.createElement("p");
    more.textContent = `${blockers.length - MAX_SHOWN} more`;
    panel.append(more);
  }
  return panel;
}
