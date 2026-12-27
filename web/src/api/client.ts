import type { components, operations } from "./types";

type Schemas = components["schemas"];
export type TransactionQuery = NonNullable<operations["listTransactions"]["parameters"]["query"]>;
export type LabelGroupQuery = NonNullable<operations["listLabelGroups"]["parameters"]["query"]>;
export type AnalyticsQuery = operations["getMonthlyAnalytics"]["parameters"]["query"];

/** A non-2xx API response. Carries only the server's safe code and message. */
export class ApiProblem extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
    this.name = "ApiProblem";
  }
}

function withQuery(path: string, query: Record<string, string | number | undefined | null>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
  }
  const text = params.toString();
  return text ? `${path}?${text}` : path;
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, { credentials: "same-origin", ...init });
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const error = body as Partial<Schemas["ApiError"]> | null;
    throw new ApiProblem(
      response.status,
      typeof error?.code === "string" ? error.code : "http_error",
      typeof error?.message === "string" ? error.message : `Request failed with status ${response.status}.`,
    );
  }
  return body as T;
}

function sendJson<T>(method: "POST" | "PUT", url: string, body?: unknown): Promise<T> {
  return request<T>(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

const imports = (id: string) => `/api/v1/imports/${encodeURIComponent(id)}`;

export const apiClient = {
  health: () => request<Schemas["HealthResponse"]>("/api/v1/health"),
  status: () => request<Schemas["WorkbookStatus"]>("/api/v1/workbook/status"),
  refresh: () => sendJson<Schemas["RefreshResponse"]>("POST", "/api/v1/workbook/refresh"),
  transactions: (query: TransactionQuery) =>
    request<Schemas["TransactionPage"]>(withQuery("/api/v1/transactions", query)),
  taxonomy: () => request<Schemas["TaxonomyResponse"]>("/api/v1/taxonomy"),
  savedTerms: () => request<Schemas["SavedTermList"]>("/api/v1/taxonomy/terms"),
  deleteSavedTerm: (body: Schemas["DeleteTermRequest"]) =>
    sendJson<Schemas["DeleteTermResponse"]>("POST", "/api/v1/taxonomy/terms/delete", body),
  createPreview: (file: File) => {
    const form = new FormData();
    form.append("statement", file, file.name);
    return request<Schemas["ImportPreview"]>("/api/v1/imports/preview", { method: "POST", body: form });
  },
  getPreview: (id: string) => request<Schemas["ImportPreview"]>(imports(id)),
  saveDecisions: (id: string, body: Schemas["DecisionRequest"]) =>
    sendJson<Schemas["ImportPreview"]>("PUT", `${imports(id)}/decisions`, body),
  apply: (id: string, body: Schemas["ApplyRequest"]) =>
    sendJson<Schemas["ApplyResponse"]>("POST", `${imports(id)}/apply`, body),
  labelGroups: (query: LabelGroupQuery) =>
    request<Schemas["LabelGroupPage"]>(withQuery("/api/v1/ledger/groups", query)),
  ledgerChanges: (body: Schemas["LedgerChangeRequest"]) =>
    sendJson<Schemas["LedgerChangeResponse"]>("POST", "/api/v1/ledger/changes", body),
  monthlyAnalytics: (query: AnalyticsQuery) =>
    request<Schemas["MonthlyAnalytics"]>(withQuery("/api/v1/analytics/monthly", query)),
  trends: (category?: string) =>
    request<Schemas["TrendsResponse"]>(withQuery("/api/v1/analytics/trends", { category })),
};

export type ApiClient = typeof apiClient;
