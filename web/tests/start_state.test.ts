import { describe, expect, it } from "vitest";
import type { components } from "../src/api/types";
import { startSteps } from "../src/features/start/start_state";

type Status = components["schemas"]["WorkbookStatus"];
const status = (patch: Partial<Status>): Status => ({
  ready: true, fingerprint: "fp", taxonomy_fingerprint: "tf", transaction_count: 0, cache_status: "current", ...patch,
});
const summary = (steps: ReturnType<typeof startSteps>) =>
  steps.map((s) => `${s.id}:${s.done ? "done" : "todo"}:${s.available ? "open" : "locked"}`);

describe("startSteps", () => {
  it("has fixed titles and links", () => {
    expect(startSteps(null, null).map((s) => [s.title, s.href])).toEqual([
      ["Load your workbook", null], ["Import a statement", "#import"],
      ["Give rows meaning", "#organize"], ["Read your month", "#analytics"],
    ]);
  });

  it("no status: only loading is open", () => {
    expect(summary(startSteps(null, null))).toEqual(["load:todo:open", "import:todo:locked", "organize:todo:locked", "analyze:todo:locked"]);
  });

  it("stale index with no rows", () => {
    expect(summary(startSteps(status({ cache_status: "stale" }), null)))
      .toEqual(["load:todo:open", "import:todo:locked", "organize:todo:locked", "analyze:todo:locked"]);
  });

  it("loaded but empty: import is next", () => {
    expect(summary(startSteps(status({}), 0))).toEqual(["load:done:open", "import:todo:open", "organize:todo:locked", "analyze:todo:locked"]);
  });

  it("rows with groups still to review", () => {
    expect(summary(startSteps(status({ transaction_count: 40 }), 5)))
      .toEqual(["load:done:open", "import:done:open", "organize:todo:open", "analyze:todo:open"]);
  });

  it("everything reviewed", () => {
    expect(summary(startSteps(status({ transaction_count: 40 }), 0)))
      .toEqual(["load:done:open", "import:done:open", "organize:done:open", "analyze:todo:open"]);
  });

  it("an unknown review count never marks organize done", () => {
    expect(startSteps(status({ transaction_count: 40 }), null)[2]!.done).toBe(false);
  });
});
