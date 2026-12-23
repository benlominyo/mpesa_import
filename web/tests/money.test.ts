import { expect, test } from "vitest";
import { formatKes } from "../src/format/money";

test("formats minor units as KES", () => {
  expect(formatKes(12550)).toContain("125.50");
  expect(formatKes(null)).toBe("—");
});

test("formats zero, negatives and large values without float drift", () => {
  expect(formatKes(0)).toContain("0.00");
  expect(formatKes(-5)).toContain("0.05");
  expect(formatKes(123456789)).toContain("1,234,567.89");
});

import { parseKesToMinor } from "../src/format/money";

test("parses KES text to integer minor units without float math", () => {
  expect(parseKesToMinor("1,234.50")).toBe(123450);
  expect(parseKesToMinor("1234.5")).toBe(123450);
  expect(parseKesToMinor("1234")).toBe(123400);
  expect(parseKesToMinor("0")).toBe(0);
  expect(parseKesToMinor(" 0.07 ")).toBe(7);
  expect(parseKesToMinor("")).toBeNull();
  expect(parseKesToMinor("   ")).toBeNull();
});

test("rejects malformed KES text", () => {
  for (const text of ["1.234", "-5", "abc", "1,23", "1..2", "+5", "1e3", "12,34,5.00"]) {
    expect(parseKesToMinor(text)).toBe("invalid");
  }
});

import { formatSignedKes } from "../src/format/money";

test("signed KES marks income with + and expenses with a true minus", () => {
  expect(formatSignedKes(100000, null)).toBe(`+${formatKes(100000)}`);
  expect(formatSignedKes(null, 12550)).toBe(`−${formatKes(12550)}`);
  expect(formatSignedKes(500, 200)).toBe(`+${formatKes(500)} / −${formatKes(200)}`);
  expect(formatSignedKes(null, null)).toBe("—");
  expect(formatSignedKes(0, null)).toBe(`+${formatKes(0)}`);
  expect(formatSignedKes(null, 1000000000)).toBe(`−${formatKes(1000000000)}`);
  expect(formatSignedKes(null, 1000000000)).toContain("10,000,000.00");
});
