import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const SRC = join(__dirname, "..", "src");
const TOKENS_FILE = join(SRC, "styles", "tokens.css");

function readTokens(): Record<string, string> {
  const text = readFileSync(TOKENS_FILE, "utf8");
  const out: Record<string, string> = {};
  for (const match of text.matchAll(/(--[a-z-]+)\s*:\s*(#[0-9a-f]{6})\b/gi)) out[match[1]!] = match[2]!.toLowerCase();
  return out;
}

function luminance(hex: string): number {
  const channel = (i: number) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel(1) + 0.7152 * channel(3) + 0.0722 * channel(5);
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

const SPEC: Record<string, string> = {
  "--bg": "#0b0b0c", "--surface": "#141416", "--raised": "#1c1c1f", "--line": "#2c2c30",
  "--ink": "#f4f4f2", "--muted": "#a3a3a8", "--suggest": "#9db4ff",
  "--warn": "#e8b75c", "--danger": "#ff8a80", "--focus": "#ffd166",
};

const PAIRS: [string, string][] = [
  ["--ink", "--bg"], ["--ink", "--surface"], ["--ink", "--raised"],
  ["--muted", "--bg"], ["--muted", "--surface"], ["--muted", "--raised"],
  ["--bg", "--ink"],
  ["--suggest", "--bg"], ["--warn", "--bg"], ["--danger", "--bg"],
  ["--suggest", "--surface"], ["--warn", "--surface"], ["--danger", "--surface"],
  ["--suggest", "--raised"], ["--warn", "--raised"], ["--danger", "--raised"],
];

function files(dir: string, ext: string[]): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return files(path, ext);
    return ext.some((e) => name.endsWith(e)) ? [path] : [];
  });
}

describe("design tokens", () => {
  const tokens = readTokens();

  it("declares every token with the spec hex", () => {
    for (const [name, hex] of Object.entries(SPEC)) expect(tokens[name], name).toBe(hex);
  });

  it.each(PAIRS)("%s on %s meets 4.5:1", (fg, bg) => {
    expect(contrast(tokens[fg]!, tokens[bg]!)).toBeGreaterThanOrEqual(4.5);
  });

  it("defines no --action token and no rule uses it", () => {
    const offenders = files(join(SRC, "styles"), [".css"]).filter((path) => readFileSync(path, "utf8").includes("--action"));
    expect(offenders).toEqual([]);
  });

  it("no hex colors outside tokens.css", () => {
    const offenders = files(SRC, [".css", ".ts"])
      .filter((path) => path !== TOKENS_FILE)
      .filter((path) => /#[0-9a-f]{3,8}\b(?![\w-])/i.test(readFileSync(path, "utf8").replace(/["'`]#[a-z][\w-]*["'`]/gi, "")));
    expect(offenders).toEqual([]);
  });
});
