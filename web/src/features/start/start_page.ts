import type { ApiClient } from "../../api/client";
import { needsReviewCount } from "../../shell/nav";
import { appStore } from "../../state/app_state";
import { startSteps, type StartStep } from "./start_state";

const R_DASHBOARD_URL = "http://127.0.0.1:7878/";

function stepItem(step: StartStep, index: number, refresh: () => Promise<void>, error: string | null): HTMLLIElement {
  const li = document.createElement("li");
  li.className = "start-step";
  li.dataset.state = step.done ? "done" : step.available ? "todo" : "locked";

  const state = document.createElement("span");
  state.className = "step-state";
  const glyph = document.createElement("span");
  glyph.setAttribute("aria-hidden", "true");
  glyph.textContent = step.done ? "✓" : String(index + 1);
  state.append(glyph, document.createTextNode(step.done ? " Done" : step.available ? " To do" : ` Do step ${index} first`));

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

  if (step.id === "load") {
    const button = document.createElement("button");
    button.type = "button";
    button.className = step.done ? "button secondary" : "button";
    button.textContent = "Refresh from workbook";
    button.addEventListener("click", () => {
      button.disabled = true;
      void refresh();
    });
    li.append(button);
    // The sidebar status is off-canvas on phones, so the failure is also said here.
    const message = document.createElement("p");
    message.className = "form-status";
    message.setAttribute("role", "status");
    if (error) {
      message.textContent = error;
      message.dataset.tone = "warn";
    }
    li.append(message);
  }
  return li;
}

/** First-run guide: four steps from an empty workbook to a readable month. */
export function createStartPage(options: { client: ApiClient; refresh: () => Promise<void> }) {
  const element = document.createElement("section");
  element.className = "start-page";
  element.setAttribute("aria-labelledby", "start-heading");

  const heading = document.createElement("h1");
  heading.id = "start-heading";
  heading.textContent = "Get started";
  const lede = document.createElement("p");
  lede.className = "lede";
  lede.textContent = "Four steps from an empty workbook to a readable month.";

  const list = document.createElement("ol");
  list.className = "start-steps";

  const explainer = document.createElement("p");
  explainer.className = "start-note";
  explainer.textContent = "Purpose, Flow, Merchant and Tags start empty. Create them by typing a name in any of those fields while you import or organize; choose Create to add it.";
  const rNote = document.createElement("p");
  rNote.className = "start-note";
  const rLink = document.createElement("a");
  rLink.href = R_DASHBOARD_URL;
  rLink.textContent = "read-only R dashboard";
  rNote.append("For monthly trends and unusual expenses, open the ", rLink, ".");

  element.append(heading, lede, list, explainer, rNote);

  let needsReview: number | null = null;
  // Refresh re-renders the list; focus goes back to the new step-1 button instead of falling to <body>.
  const refreshFromStep = async () => {
    try {
      await options.refresh();
    } finally {
      await load();
      list.querySelector<HTMLButtonElement>(".start-step button")?.focus();
    }
  };
  const render = () => {
    const steps = startSteps(appStore.get().status, needsReview);
    const items = steps.map((step, index) => stepItem(step, index, refreshFromStep, appStore.get().statusError));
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
