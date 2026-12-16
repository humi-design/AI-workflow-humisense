import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ShellContext } from "@/components/layout/shell-context";
import { QueryProvider } from "@/providers/query-provider";
import { ThemeProvider } from "@/providers/theme-provider";

import { WorkforcePage } from "./workforce";

const agent = {
  id: "agent-1",
  key: "production-agent",
  name: "Production Agent",
  description: "Monitors production flow and prepares operational actions.",
  agent_type: "production",
  responsibilities: ["Summarize line and machine status.", "Escalate consequential changes."],
  provider: null,
  model: null,
  input_schema: { type: "object" },
  output_schema: { type: "object" },
  allowed_tools: ["read_production_summary", "prepare_report"],
  denied_tools: ["plc_write"],
  permission_scope: ["work.read", "industrial.read"],
  execution_limits: { max_steps: 8, require_verification: true },
  status: "active",
  enabled: true,
  max_steps: 8,
  is_system: true,
  run_count: 2,
  active_runs: 0,
  failed_runs: 0,
  last_run_at: "2026-12-16T08:00:00",
  created_at: "2026-12-16T07:00:00",
  updated_at: "2026-12-16T07:00:00",
};

const run = {
  id: "run-1",
  agent_id: agent.id,
  agent_name: agent.name,
  status: "completed",
  input_text: "Prepare a production report.",
  goal: "Prepare a production report.",
  output_text: "The report was prepared and verified.",
  understanding_json: { goal: "Prepare a production report.", missing_information: [] },
  plan_json: { steps: [] },
  result_json: { summary: "Verified report." },
  verification_json: { status: "verified" },
  risk_level: "low",
  idempotency_key: null,
  task_id: "task-1",
  escalation_task_id: null,
  error_code: null,
  error_message: null,
  trace_id: "trace-1",
  requested_by_user_id: "user-1",
  started_at: "2026-12-16T08:00:00",
  completed_at: "2026-12-16T08:01:00",
  created_at: "2026-12-16T08:00:00",
  updated_at: "2026-12-16T08:01:00",
};

const approval = {
  id: "approval-1",
  organization_id: "org-1",
  task_id: "task-1",
  requested_by_user_id: "user-1",
  decided_by_user_id: null,
  proposed_action: "send_external_communication",
  target_type: "agent_action",
  target_id: agent.id,
  change_summary: "Queue the approved external message.",
  payload: { tool: "send_external_communication", arguments: { subject: "Status" } },
  version: 1,
  parameters_hash: "a".repeat(64),
  evidence_json: [],
  status: "pending",
  expires_at: null,
  decided_at: null,
  decision_note: null,
  revision_requested_at: null,
  revision_note: null,
  reassigned_to_user_id: null,
  reassigned_at: null,
  edited_by_user_id: null,
  edited_at: null,
  superseded_at: null,
  executed_at: null,
  execution_result: null,
  verification_result: null,
  created_at: "2026-12-16T08:00:00",
  updated_at: "2026-12-16T08:00:00",
};

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

describe("AI workforce page", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: string | URL | Request) => {
        const url = String(input);
        if (url.includes("/workforce/overview")) {
          return jsonResponse({
            active_agents: 1,
            assigned_work: 1,
            running_executions: 0,
            completed_work: 1,
            failed_work: 0,
            awaiting_approval: 1,
            awaiting_employee: 0,
            recent_runs: [run],
            pending_approvals: [approval],
            agents: [agent],
          });
        }
        if (url.includes("/workforce/agents")) {
          return jsonResponse([agent]);
        }
        if (url.includes("/workforce/runs")) {
          return jsonResponse([run]);
        }
        if (url.includes("/workforce/approvals/approval-1")) {
          return jsonResponse(approval);
        }
        if (url.includes("/workforce/approvals")) {
          return jsonResponse([approval]);
        }
        if (url.includes("/workforce/tools")) {
          return jsonResponse({
            tools: [
              {
                name: "send_external_communication",
                description: "Queue an approved external email.",
                category: "consequential",
                required_permission: "work.write",
                consequential: true,
                idempotent: true,
                max_attempts: 1,
                implemented: true,
                input_schema: {},
                output_schema: {},
              },
            ],
            always_denied: ["plc_write", "shell", "raw_sql"],
            agent_blueprints: [],
          });
        }
        return jsonResponse([]);
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  function renderPage() {
    return render(
      <ThemeProvider>
        <QueryProvider>
          <ShellContext.Provider
            value={{
              organization: { id: "org-1", name: "Test Org", slug: "test-org" },
              organizations: [{ id: "org-1", name: "Test Org", slug: "test-org" }],
              setOrganization: vi.fn(),
              openSearch: vi.fn(),
              openNotifications: vi.fn(),
              openCompanion: vi.fn(),
              closeCompanion: vi.fn(),
            }}
          >
            <WorkforcePage />
          </ShellContext.Provider>
        </QueryProvider>
      </ThemeProvider>,
    );
  }

  it("shows the workforce overview and opens a bounded agent", async () => {
    const user = userEvent.setup();
    renderPage();

    expect(await screen.findByRole("heading", { name: "AI Workforce" })).toBeInTheDocument();
    expect(await screen.findByText("Production Agent")).toBeInTheDocument();
    expect(screen.getAllByText("Active agents").length).toBeGreaterThan(0);
    expect(screen.getByText("plc_write")).toBeInTheDocument();

    await user.click(screen.getByText("Production Agent"));
    expect(await screen.findByText("Operating boundary")).toBeInTheDocument();
    expect(screen.getByText("read_production_summary, prepare_report")).toBeInTheDocument();
  });

  it("shows a pending approval with human-control actions", async () => {
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole("button", { name: /Approvals/ }));
    expect(await screen.findByText("send_external_communication")).toBeInTheDocument();
    await user.click(screen.getByText("send_external_communication"));
    expect((await screen.findAllByText("Human control")).length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reject" })).toBeInTheDocument();
  });
});
