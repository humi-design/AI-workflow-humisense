import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { QueryProvider } from "@/providers/query-provider";
import { ThemeProvider } from "@/providers/theme-provider";

import { ProductionPage } from "./production";

const reading = {
  metric: "temperature",
  label: "Temperature",
  tag_id: "tag-1",
  tag_key: "temp",
  tag_name: "Bearing temperature",
  unit: "degC",
  value: 80,
  value_text: null,
  quality: "good",
  recorded_at: "2026-12-16T08:00:00",
  source: "canary",
  data_origin: "REAL",
  aggregation: "avg",
  is_stale: false,
  status: "ok",
  detail: null,
};

const machine = {
  id: "machine-1",
  code: "PRESS-1",
  name: "Press 1",
  machine_type: "press",
  status: "running",
  production_line_id: "line-1",
  production_line_name: "Assembly line 1",
  metrics: { temperature: reading },
  readings: [reading],
  quality_summary: { good: 1, uncertain: 0, bad: 0, missing: 0, stale: 0 },
  last_updated: "2026-12-16T08:00:00",
  data_status: "ok",
  data_detail: null,
};

const line = {
  id: "line-1",
  code: "LINE-1",
  name: "Assembly line 1",
  site: "Plant A",
  status: "active",
  machine_count: 1,
  running_count: 1,
  output: {
    key: "production_output",
    label: "Production output",
    value: 70,
    unit: "parts",
    status: "ok",
    detail: null,
    target_value: 100,
    achievement_percent: 70,
    sample_count: 3,
    source_timestamp: "2026-12-16T08:00:00",
  },
  utilization: {
    key: "utilization",
    label: "Utilization",
    value: 95,
    unit: "%",
    status: "ok",
    detail: null,
    target_value: null,
    achievement_percent: null,
    sample_count: 1,
    source_timestamp: "2026-12-16T08:00:00",
  },
  downtime: {
    key: "downtime",
    label: "Downtime",
    value: 30,
    unit: "minutes",
    status: "ok",
    detail: null,
    target_value: null,
    achievement_percent: null,
    sample_count: 1,
    source_timestamp: "2026-12-16T08:00:00",
  },
  active_alerts: 1,
  data_status: "ok",
};

const dashboard = {
  generated_at: "2026-12-16T08:00:00",
  period_start: "2026-12-15T08:00:00",
  period_end: "2026-12-16T08:00:00",
  kpis: [
    {
      key: "production_output",
      label: "Production output",
      value: 70,
      display_value: "70",
      unit: "parts",
      target_value: 100,
      status: "ok",
      tone: "ok",
      detail: "Sum of known line output.",
    },
  ],
  machines: [machine],
  lines: [line],
  active_alerts: [],
  recent_anomalies: [],
  output_trend: {
    key: "production_count_series",
    label: "Production output",
    metric: "production_count",
    unit: "parts",
    aggregation: "delta",
    granularity: "hour",
    points: [
      {
        bucket_start: "2026-12-16T07:00:00",
        bucket_end: "2026-12-16T08:00:00",
        label: "2026-12-16 07:00",
        value: 70,
        sample_count: 2,
        status: "ok",
      },
    ],
    status: "ok",
    detail: null,
  },
  report_types: ["daily_production"],
};

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Production intelligence page", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: string | URL | Request) => {
        const url = String(input);
        if (url.includes("/production/dashboard")) return jsonResponse(dashboard);
        if (url.includes("/production/health")) {
          return jsonResponse({
            generated_at: "2026-12-16T08:00:00",
            line_count: 1,
            machine_count: 1,
            tag_count: 1,
            readings_last_hour: 12,
            stale_tag_count: 0,
            open_alert_count: 0,
            data_status: "ok",
            detail: null,
          });
        }
        if (url.includes("/production/trends")) {
          return jsonResponse({
            start: dashboard.period_start,
            end: dashboard.period_end,
            granularity: "hour",
            series: [dashboard.output_trend],
          });
        }
        return jsonResponse([]);
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders machine readings, target versus actual and the production trend", async () => {
    render(
      <MemoryRouter>
        <ThemeProvider>
          <QueryProvider>
            <ProductionPage />
          </QueryProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );

    expect(
      await screen.findByRole("heading", { name: "Production intelligence" }),
    ).toBeInTheDocument();
    expect(await screen.findByText("Press 1")).toBeInTheDocument();
    expect(screen.getByText("80.00 degC")).toBeInTheDocument();
    expect(screen.getAllByText("70.00 parts").length).toBeGreaterThan(0);
    expect(screen.getByText("100 parts")).toBeInTheDocument();
    expect(screen.getByText("70.0%")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Production output trend" })).toBeInTheDocument();
  });
});
