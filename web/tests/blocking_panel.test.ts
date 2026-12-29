import { describe, expect, test, vi } from "vitest";
import { renderBlockingPanel } from "../src/features/import/blocking_panel";
import type { components } from "../src/api/types";

type Blocker = components["schemas"]["PreviewBlocker"];
const blocker = (id: string | null, code: Blocker["code"] = "not_approved"): Blocker => ({ transaction_id: id, code, message: `msg ${id}` });

describe("blocking panel", () => {
  test("lists one item per blocker with its message and a jump button per row", () => {
    const onJump = vi.fn();
    const panel = renderBlockingPanel([blocker("a"), blocker("b", "duplicate_undecided")], (id) => `Row ${id}`, onJump);
    const items = panel.querySelectorAll("li");
    expect(items).toHaveLength(2);
    expect(items[0]!.textContent).toContain("msg a");
    items[1]!.querySelector("button")!.click();
    expect(onJump).toHaveBeenCalledWith("b");
  });

  test("a preview-wide blocker has no jump button", () => {
    const panel = renderBlockingPanel([blocker(null, "error_issue")], (id) => id, vi.fn());
    expect(panel.querySelector("li")!.textContent).toContain("msg null");
    expect(panel.querySelector("button")).toBeNull();
  });

  test("shows at most 50 items and an N more line", () => {
    const many = Array.from({ length: 53 }, (_, i) => blocker(`r${i}`));
    const panel = renderBlockingPanel(many, (id) => id, vi.fn());
    expect(panel.querySelectorAll("li")).toHaveLength(50);
    expect(panel.textContent).toContain("3 more");
  });
});
