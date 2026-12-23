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
      ["Import a statement", "#import"], ["Give rows categories", "#organize"], ["Read your month", "#analytics"],
    ]);
  });

  it("gives the organize step its categories detail", () => {
    expect(startSteps(null, null)[1]!.detail).toBe(
      "Give each group of rows a Purpose, Flow, Merchant and Tags, all at once. Type a name to create a new one.",
    );
  });

  it("no status: everything is locked", () => {
    expect(summary(startSteps(null, null))).toEqual(["import:todo:locked", "organize:todo:locked", "analyze:todo:locked"]);
  });

  it("an empty workbook: import is open at once, with no refresh first", () => {
    expect(summary(startSteps(status({}), 0))).toEqual(["import:todo:open", "organize:todo:locked", "analyze:todo:locked"]);
  });

  it("a stale index with rows still counts as imported", () => {
    expect(summary(startSteps(status({ cache_status: "stale", transaction_count: 40 }), 5)))
      .toEqual(["import:done:open", "organize:todo:open", "analyze:todo:open"]);
  });

  it("rows with groups still to review", () => {
    expect(summary(startSteps(status({ transaction_count: 40 }), 5)))
      .toEqual(["import:done:open", "organize:todo:open", "analyze:todo:open"]);
  });

  it("everything reviewed", () => {
    expect(summary(startSteps(status({ transaction_count: 40 }), 0)))
      .toEqual(["import:done:open", "organize:done:open", "analyze:todo:open"]);
  });

  it("an unknown review count never marks organize done", () => {
    expect(startSteps(status({ transaction_count: 40 }), null)[1]!.done).toBe(false);
  });
});
