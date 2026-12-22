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
