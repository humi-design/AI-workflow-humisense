import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  acknowledgeProductionAlert,
  createProductionTarget,
  evaluateProductionAlerts,
  fetchProductionAlerts,
  fetchProductionDashboard,
  fetchProductionTrends,
  generateProductionReport,
} from "./production";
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
  fetchMock.mockImplementation(() => Promise.resolve(jsonResponse({})));
  vi.stubGlobal("fetch", fetchMock);
  setAccessToken("test-token");
});

describe("Production intelligence API client", () => {
  it("reads the tenant-scoped dashboard with the verified bearer token", async () => {
    await fetchProductionDashboard({ production_line_id: "line-1" });
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/v1/production/dashboard?production_line_id=line-1");
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer test-token");
    expect((init.headers as Record<string, string>)["X-Tenant-ID"]).toBeUndefined();
    expect((init.headers as Record<string, string>)["X-Organization-ID"]).toBeUndefined();
  });

  it("passes trend granularity, metric and scope as query parameters", async () => {
    await fetchProductionTrends({
      granularity: "shift",
      metric: "vibration",
      machine_id: "machine-1",
    });
    const [url] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe(
      "/api/v1/production/trends?granularity=shift&metric=vibration&machine_id=machine-1",
    );
  });

  it("filters alerts and posts alert actions without a tenant header", async () => {
    await fetchProductionAlerts({ status: "open", limit: 25 });
    const [listUrl] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(listUrl).toBe("/api/v1/production/alerts?status=open&limit=25");

    await evaluateProductionAlerts();
    const [evaluateUrl, evaluateInit] = fetchMock.mock.calls[1] as [string, RequestInit];
    expect(evaluateUrl).toBe("/api/v1/production/alerts/evaluate");
    expect(evaluateInit.method).toBe("POST");

    await acknowledgeProductionAlert("alert-1");
    const [ackUrl, ackInit] = fetchMock.mock.calls[2] as [string, RequestInit];
    expect(ackUrl).toBe("/api/v1/production/alerts/alert-1/acknowledge");
    expect((ackInit.headers as Record<string, string>)["X-Tenant-ID"]).toBeUndefined();
  });

  it("creates explicit targets and evidence-based reports", async () => {
    await createProductionTarget({
      production_line_id: "line-1",
      metric_key: "production_count",
      period: "daily",
      target_value: 120,
      unit: "parts",
    });
    const [targetUrl, targetInit] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(targetUrl).toBe("/api/v1/production/targets");
    expect(JSON.parse(String(targetInit.body))).toEqual({
      production_line_id: "line-1",
      metric_key: "production_count",
      period: "daily",
      target_value: 120,
      unit: "parts",
    });

    await generateProductionReport({
      report_type: "daily_production",
      period_start: "2026-12-15T00:00:00Z",
      period_end: "2026-12-16T00:00:00Z",
      production_line_id: "line-1",
    });
    const [reportUrl, reportInit] = fetchMock.mock.calls[1] as [string, RequestInit];
    expect(reportUrl).toBe("/api/v1/production/reports");
    expect(JSON.parse(String(reportInit.body))).toMatchObject({
      report_type: "daily_production",
      production_line_id: "line-1",
    });
  });
});
