import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  fetchMlFindings,
  runMlAnomaly,
  trainMlVersion,
} from "./ai";
import { setAccessToken } from "./session";

const fetchMock = vi.fn();

function jsonResponse(payload: unknown) {
  return new Response(JSON.stringify(payload), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

beforeEach(() => {
  fetchMock.mockReset();
  fetchMock.mockResolvedValue(jsonResponse({ items: [], total: 0, limit: 50, offset: 0 }));
  vi.stubGlobal("fetch", fetchMock);
  setAccessToken("test-token");
});

describe("ML intelligence API client", () => {
  it("scopes finding queries and sends the verified bearer token", async () => {
    await fetchMlFindings({ machine_id: "machine-1", status: "open", limit: 10 });
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/v1/ml/findings?machine_id=machine-1&status=open&limit=10");
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer test-token");
  });

  it("posts anomaly inference without a tenant header", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse({ status: "ok", findings: [] }));
    await runMlAnomaly({ machine_id: "machine-1", method: "robust_zscore" });
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/v1/ml/inference/anomaly");
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual({
      machine_id: "machine-1",
      method: "robust_zscore",
    });
    expect((init.headers as Record<string, string>)["X-Tenant-ID"]).toBeUndefined();
  });

  it("encodes model names and posts the training payload", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse({ job_id: "job-1", status: "queued" }));
    await trainMlVersion("line 1/anomaly", {
      model_type: "isolation_forest",
      machine_id: "machine-1",
      window_days: 7,
    });
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/v1/ml/models/line%201%2Fanomaly/train");
    expect(JSON.parse(String(init.body))).toMatchObject({
      model_type: "isolation_forest",
      machine_id: "machine-1",
      window_days: 7,
    });
  });
});
