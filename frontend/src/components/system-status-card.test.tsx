import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { SystemStatusCard } from "./system-status-card";
import type { HealthSummaryResponse, ServiceMeta } from "@/lib/api/types";

const health: HealthSummaryResponse = {
  status: "ok",
  service: "Humisense Brain API",
  version: "0.1.0",
  environment: "production",
  timestamp: "2026-01-02T03:04:05Z",
  uptime_seconds: 3_725,
  checks: {
    database: { status: "ok", latency_ms: 1.28, detail: null },
  },
};

const meta: ServiceMeta = {
  name: "Humisense Brain API",
  version: "0.1.0",
  environment: "production",
  api_prefix: "/api/v1",
  modules: ["api", "core"],
};

describe("SystemStatusCard", () => {
  it("renders an operational summary", () => {
    render(
      <SystemStatusCard
        health={health}
        meta={meta}
        isLoading={false}
        error={null}
        onRefresh={() => {}}
      />,
    );

    expect(screen.getByText("Operational")).toBeInTheDocument();
    expect(screen.getByText("Connected")).toBeInTheDocument();
    expect(screen.getByText("1.3 ms")).toBeInTheDocument();
    expect(screen.getByText("production")).toBeInTheDocument();
    expect(screen.getByText("1h 2m")).toBeInTheDocument();
    expect(screen.getByText("/api/v1")).toBeInTheDocument();
  });

  it("renders a degraded state", () => {
    render(
      <SystemStatusCard
        health={{
          ...health,
          status: "degraded",
          checks: { database: { status: "unavailable", latency_ms: null, detail: "down" } },
        }}
        isLoading={false}
        error={null}
        onRefresh={() => {}}
      />,
    );

    expect(screen.getAllByText("Degraded").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Unavailable")).toBeInTheDocument();
  });

  it("renders an error state", () => {
    render(
      <SystemStatusCard
        isLoading={false}
        error="The API is unreachable."
        onRefresh={() => {}}
      />,
    );

    expect(screen.getByText("Unreachable")).toBeInTheDocument();
    expect(screen.getByText("The API is unreachable.")).toBeInTheDocument();
  });

  it("renders a loading state", () => {
    const { container } = render(
      <SystemStatusCard isLoading error={null} onRefresh={() => {}} />,
    );

    expect(screen.getByText("Checking")).toBeInTheDocument();
    expect(container.querySelector('[aria-busy="true"]')).not.toBeNull();
  });

  it("calls the refresh callback", async () => {
    const onRefresh = vi.fn();
    render(
      <SystemStatusCard
        health={health}
        isLoading={false}
        error={null}
        onRefresh={onRefresh}
      />,
    );

    await userEvent.click(screen.getByRole("button", { name: /refresh system status/i }));
    expect(onRefresh).toHaveBeenCalledOnce();
  });
});
