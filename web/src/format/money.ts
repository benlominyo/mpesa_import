const kes = new Intl.NumberFormat("en-KE", { style: "currency", currency: "KES" });

/** Display only: amounts stay integer minor units everywhere else. */
export function formatKes(minor: number | null): string {
  return minor === null ? "—" : kes.format(minor / 100);
}
