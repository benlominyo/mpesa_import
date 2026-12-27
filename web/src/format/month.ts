/** "January 2026" from "2026-01" or "2026-01-…". */
export function monthHeading(dateIso: string): string {
  const [year, month] = dateIso.split("-").map(Number);
  return new Date(Date.UTC(year!, month! - 1)).toLocaleString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });
}
