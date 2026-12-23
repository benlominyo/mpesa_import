const kes = new Intl.NumberFormat("en-KE", { style: "currency", currency: "KES" });

/** Display only: amounts stay integer minor units everywhere else. */
export function formatKes(minor: number | null): string {
  return minor === null ? "—" : kes.format(minor / 100);
}

const KES_TEXT = /^(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{1,2}))?$/;

/**
 * Parse owner-typed KES ("1,234.50") to integer minor units with string math,
 * so no binary float rounding touches the amount. Empty text is null.
 */
export function parseKesToMinor(text: string): number | null | "invalid" {
  const trimmed = text.trim();
  if (trimmed === "") return null;
  const match = KES_TEXT.exec(trimmed);
  if (!match) return "invalid";
  const [whole = "", cents = ""] = trimmed.split(".");
  const minor = Number(whole.replaceAll(",", "") + cents.padEnd(2, "0"));
  return Number.isSafeInteger(minor) ? minor : "invalid";
}

/** "+KES 1,000.00", "−KES 125.50" (U+2212 minus), both joined with " / ", or "—" when the row has neither. */
export function formatSignedKes(incomeMinor: number | null, expenseMinor: number | null): string {
  const parts: string[] = [];
  if (incomeMinor !== null) parts.push(`+${formatKes(incomeMinor)}`);
  if (expenseMinor !== null) parts.push(`−${formatKes(expenseMinor)}`);
  return parts.length ? parts.join(" / ") : "—";
}
