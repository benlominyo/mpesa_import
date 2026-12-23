import { existsSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const WEB = join(__dirname, "..");
const FONTS_CSS = join(WEB, "src", "styles", "fonts.css");
const BASE_CSS = join(WEB, "src", "styles", "base.css");

function fontFaces(): string[] {
  return [...readFileSync(FONTS_CSS, "utf8").matchAll(/@font-face\s*\{[^}]*\}/g)].map((m) => m[0]);
}

describe("bundled fonts", () => {
  it("every @font-face url points to a committed woff2 with its license beside it", () => {
    const faces = fontFaces();
    expect(faces.length).toBe(2);
    for (const face of faces) {
      const name = /url\("\/fonts\/([a-z0-9-]+)\.woff2"\)/.exec(face)?.[1];
      expect(name, face).toBeTruthy();
      const file = join(WEB, "public", "fonts", `${name}.woff2`);
      expect(statSync(file).size).toBeGreaterThan(10_000);
      expect(readFileSync(file).subarray(0, 4).toString("latin1")).toBe("wOF2");
      const slug = name!.replace(/-latin-wght$/, "");
      const license = join(WEB, "public", "fonts", `${slug}-OFL.txt`);
      expect(existsSync(license), license).toBe(true);
      expect(readFileSync(license, "utf8").toUpperCase()).toContain("SIL OPEN FONT LICENSE");
    }
  });

  it("every @font-face uses font-display: swap", () => {
    for (const face of fontFaces()) expect(face).toMatch(/font-display:\s*swap/);
  });

  it("headings use the serif token and the scale", () => {
    const h1 = /(^|\n)h1\s*\{[^}]*\}/.exec(readFileSync(BASE_CSS, "utf8"))?.[0] ?? "";
    expect(h1).toContain("var(--font-serif)");
    expect(h1).toContain("font-weight: 700");
    expect(h1).toContain("font-size: 2.5rem");
  });
});
