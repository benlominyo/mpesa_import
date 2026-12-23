import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const MOTION = readFileSync(join(__dirname, "..", "src", "styles", "motion.css"), "utf8");

describe("motion.css", () => {
  it("in-prose links without an underline keep a non-color cue", () => {
    // Ink on muted text is under 3:1, so color alone would not mark these links.
    expect(MOTION).toMatch(/\.lede a, \.page-note a \{[^}]*font-weight: 600/);
  });

  it("keeps focused controls clear of the sticky page bar on wide screens", () => {
    expect(MOTION).toMatch(/@media \(min-width: 48rem\) \{\s*html \{ scroll-padding-top: 3rem; \}/);
  });

  it("never transitions all properties", () => {
    expect(MOTION).not.toMatch(/transition:\s*all/);
  });
});
