import type { ApiClient } from "../../api/client";
import { needsReviewCount } from "../../shell/nav";
import { appStore } from "../../state/app_state";
import { startSteps, type StartStep } from "./start_state";

const R_DASHBOARD_URL = "http://127.0.0.1:7878/";

function stepItem(step: StartStep, index: number): HTMLLIElement {
  const li = document.createElement("li");
  li.className = "start-step";
  li.dataset.state = step.done ? "done" : step.available ? "todo" : "locked";

  const state = document.createElement("span");
  state.className = "step-state";
  const glyph = document.createElement("span");
  glyph.setAttribute("aria-hidden", "true");
  glyph.textContent = step.done ? "✓" : String(index + 1);
  state.append(glyph, document.createTextNode(step.done ? " Done" : step.available ? " To do" : index === 0 ? " Waiting for the workbook" : " Do step 1 first"));

  const title = document.createElement("h2");
  title.className = "step-title";
  if (step.href && step.available) {
    const link = document.createElement("a");
    link.href = step.href;
    link.textContent = step.title;
    title.append(link);
  } else {
    title.textContent = step.title;
  }
  const detail = document.createElement("p");
  detail.className = "step-detail";
  detail.textContent = step.detail;
  li.append(state, title, detail);

  return li;
}

/** First-run guide: three steps from an empty workbook to a readable month. */
export function createStartPage(options: { client: ApiClient; refresh: () => Promise<void> }) {
  const element = document.createElement("section");
  element.className = "start-page";
  element.setAttribute("aria-labelledby", "start-heading");

  const heading = document.createElement("h1");
  heading.id = "start-heading";
  heading.textContent = "Get started";
  const lede = document.createElement("p");
  lede.className = "lede";
  lede.textContent = "Three steps from an empty workbook to a readable month.";

  // The sidebar status is off-canvas on phones, so an API failure is also said here.
  const message = document.createElement("p");
  message.className = "form-status";
  message.setAttribute("role", "status");

  const list = document.createElement("ol");
  list.className = "start-steps";

  // Refresh is a sync action after editing the workbook in Excel, not a step.
  const refreshBlock = document.createElement("div");
  refreshBlock.className = "start-refresh";
  const refreshNote = document.createElement("p");
  refreshNote.className = "start-note";
  refreshNote.textContent = "Edited the workbook in Excel? Refresh so the app reads your changes.";
  const refreshButton = document.createElement("button");
  refreshButton.type = "button";
  refreshButton.className = "button secondary";
  refreshButton.textContent = "Refresh from workbook";
  refreshBlock.append(refreshNote, refreshButton);

  const explainer = document.createElement("p");
  explainer.className = "start-note";
  explainer.textContent = "Purpose, Flow, Merchant and Tags start empty. Create them by typing a name in any of those fields while you import or organize; choose Create to add it.";
  const rNote = document.createElement("p");
  rNote.className = "start-note";
  const rLink = document.createElement("a");
  rLink.href = R_DASHBOARD_URL;
  rLink.textContent = "read-only R dashboard";
  rNote.append("For monthly trends and unusual expenses, open the ", rLink, ".");

  element.append(heading, lede, message, list, refreshBlock, explainer, rNote);

  let needsReview: number | null = null;
  // Refresh re-renders the list; focus stays on the button instead of falling to <body>.
  refreshButton.addEventListener("click", () => {
    refreshButton.disabled = true;
    void (async () => {
      try {
        await options.refresh();
      } finally {
        await load();
        refreshButton.disabled = false;
        refreshButton.focus();
      }
    })();
  });
  const render = () => {
    const { status, statusError } = appStore.get();
    message.textContent = statusError ?? "";
    if (statusError) message.dataset.tone = "warn";
    else delete message.dataset.tone;
    const steps = startSteps(status, needsReview);
    const items = steps.map((step, index) => stepItem(step, index));
    // Only the next thing to do is highlighted.
    const next = steps.findIndex((step) => step.available && !step.done);
    if (next >= 0) items[next]!.dataset.next = "true";
    list.replaceChildren(...items);
  };

  const load = async () => {
    needsReview = appStore.get().status ? await needsReviewCount(options.client) : null;
    render();
  };

  appStore.subscribe(() => void load());
  window.addEventListener("finance:refreshed", () => void load());
  render();
  return { element, load };
}
