import { afterEach, describe, expect, test, vi } from "vitest";
import { ApiProblem, apiClient } from "../src/api/client";

function mockFetch(status: number, body: unknown) {
  const fetchMock = vi.fn(async () =>
    new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const page = { page: 1, page_size: 25, total: 0, rows: [] };

describe("apiClient", () => {
  test("uses same-origin relative URLs", async () => {
    const fetchMock = mockFetch(200, page);
    await apiClient.transactions({ page: 1, page_size: 25 });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect((fetchMock.mock.calls[0] as unknown as [string])[0]).toBe("/api/v1/transactions?page=1&page_size=25");
  });

  test("labelGroups builds its query string and leaves out unset values", async () => {
    const fetchMock = mockFetch(200, {});
    await apiClient.labelGroups({ status: "all", q: "kplc & co", page: 2, page_size: 25 });
    await apiClient.labelGroups({ status: "needs_review", q: undefined, page: 1, page_size: 10 });
    const urls = (fetchMock.mock.calls as unknown as [string][]).map((c) => c[0]);
    expect(urls).toEqual([
      "/api/v1/ledger/groups?status=all&q=kplc+%26+co&page=2&page_size=25",
      "/api/v1/ledger/groups?status=needs_review&page=1&page_size=10",
    ]);
  });

  test("decision body sends every key, nulls included", async () => {
    const fetchMock = mockFetch(200, {});
    await apiClient.saveDecisions("p1", {
      source_fingerprint: "s",
      taxonomy_fingerprint: "t",
      decisions: [
        {
          transaction_id: "row-1",
          purpose_leaf_id: null,
          flow_id: null,
          tag_ids: [],
          merchant_id: null,
          owner_approved: false,
          duplicate_decision: null,
          left_out: false,
        },
      ],
    });
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/v1/imports/p1/decisions");
    expect(init.method).toBe("PUT");
    const sent = JSON.parse(init.body as string);
    expect(Object.keys(sent.decisions[0]).sort()).toEqual(
      ["duplicate_decision", "flow_id", "left_out", "merchant_id", "owner_approved", "purpose_leaf_id", "tag_ids", "transaction_id"],
    );
  });

  test("non-2xx becomes ApiProblem with code and message", async () => {
    mockFetch(409, { code: "stale_preview", message: "The workbook changed." });
    const error = await apiClient
      .apply("p1", { confirmed: true, source_fingerprint: "s", taxonomy_fingerprint: "t" })
      .catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiProblem);
    expect(error).toMatchObject({ status: 409, code: "stale_preview", message: "The workbook changed." });
  });

  test("non-JSON error body still becomes ApiProblem", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("gateway down", { status: 502 })));
    const error = await apiClient.status().catch((e: unknown) => e);
    expect(error).toMatchObject({ status: 502, code: "http_error" });
  });

  test("never logs bodies or query values", async () => {
    const spies = (["log", "info", "debug", "warn", "error"] as const).map((m) =>
      vi.spyOn(console, m).mockImplementation(() => {}),
    );
    mockFetch(200, { ...page, rows: [{ description: "SECRET-SHOP" }] });
    await apiClient.transactions({ page: 1, page_size: 25, q: "SECRET-QUERY" });
    mockFetch(409, { code: "stale_preview", message: "SECRET-MESSAGE" });
    await apiClient.refresh().catch(() => {});
    for (const spy of spies) expect(spy).not.toHaveBeenCalled();
  });

  test("preview upload sends the file as multipart statement", async () => {
    const fetchMock = mockFetch(201, {});
    await apiClient.createPreview(new File(["%PDF"], "s.pdf", { type: "application/pdf" }));
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/v1/imports/preview");
    expect((init.body as FormData).get("statement")).toBeInstanceOf(File);
  });

  test("analytics omits unset mapping parameters", async () => {
    const fetchMock = mockFetch(200, {});
    await apiClient.monthlyAnalytics({ period: "2026-01", food_root_id: "root", flow_expense: undefined });
    expect((fetchMock.mock.calls[0] as unknown as [string])[0]).toBe("/api/v1/analytics/monthly?period=2026-01&food_root_id=root");
  });

  test("ledger group and change endpoints", async () => {
    const fetchMock = mockFetch(200, {});
    await apiClient.labelGroups({ page: 1 } as never);
    await apiClient.ledgerChanges({} as never);
    const calls = fetchMock.mock.calls as unknown as [string, RequestInit | undefined][];
    expect(calls[0]![0]).toMatch(/^\/api\/v1\/ledger\/groups/);
    expect(calls[1]![0]).toBe("/api/v1/ledger/changes");
    expect(calls[1]![1]?.method).toBe("POST");
  });
});
