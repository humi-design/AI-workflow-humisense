import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "@/App";
import { QueryProvider } from "@/providers/query-provider";
import { ThemeProvider } from "@/providers/theme-provider";

const authBundle = {
  access_token: "test-access-token",
  token_type: "bearer",
  expires_in: 900,
  csrf_token: "test-csrf",
  session_id: "session-test",
  user: {
    id: "user-test",
    organization_id: "org-test",
    email: "maya.chen@northriver.example",
    full_name: "Maya Chen",
    is_active: true,
    is_superuser: false,
    email_verified_at: null,
    last_login_at: null,
    created_at: "2026-01-01T00:00:00Z",
  },
  organization: {
    id: "org-test",
    name: "North River Works",
    slug: "north-river",
    is_active: true,
    created_at: "2026-01-01T00:00:00Z",
  },
  memberships: [
    {
      id: "membership-test",
      organization_id: "org-test",
      organization_name: "North River Works",
      organization_slug: "north-river",
      user_id: "user-test",
      status: "active",
      joined_at: "2026-01-01T00:00:00Z",
      roles: ["owner"],
    },
  ],
  roles: ["owner"],
  permissions: ["organization.read"],
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function renderAt(path: string) {
  window.history.pushState({}, "", path);
  return render(
    <ThemeProvider>
      <QueryProvider>
        <App />
      </QueryProvider>
    </ThemeProvider>,
  );
}

describe("Humisense application shell", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    window.localStorage.clear();
    let createdWorkItem: Record<string, unknown> | null = null;
    let createdInboxItem: Record<string, unknown> | null = null;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: string | URL | Request, init?: RequestInit) => {
        const url = String(input);
        if (url.includes("/auth/refresh")) {
          return jsonResponse(authBundle);
        }
        if (url.endsWith("/inbox/items") && init?.method === "POST") {
          const body = JSON.parse(String(init.body)) as Record<string, unknown>;
          createdWorkItem = {
            id: "work-test",
            organization_id: "org-test",
            source: "manual",
            source_record_id: "manual-test",
            title: body.title,
            description: body.description ?? null,
            priority: body.priority,
            status: "new",
            category: body.category ?? null,
            assigned_employee_id: null,
            due_at: null,
            created_at: "2026-01-01T00:00:00Z",
          };
          createdInboxItem = {
            id: "work_item:work-test",
            item_type: "work_item",
            item_id: "work-test",
            categories: ["all", "needs_attention"],
            primary_category: "needs_attention",
            title: body.title,
            source: body.source ?? "manual",
            source_label: "Manual",
            sender: null,
            sender_email: null,
            received_at: "2026-01-01T00:00:00Z",
            context: body.description ?? null,
            priority: body.priority ?? "normal",
            assigned_employee_id: null,
            assigned_employee_name: null,
            status: "new",
            ai_status: null,
            due_at: null,
            next_recommended_action: "Assign an owner so the work can move forward.",
            original_source_reference: null,
            work_item_id: "work-test",
            task_id: null,
            approval_id: null,
            approval_status: null,
            latest_ai_execution_id: null,
            latest_ai_execution_status: null,
            investigation_id: null,
            document_id: null,
            anomaly_id: null,
            synthetic: false,
            is_overdue: false,
            updated_at: "2026-01-01T00:00:00Z",
            metadata_json: {},
          };
          return jsonResponse(createdInboxItem, 201);
        }
        if (url.includes("/inbox/items/work_item/") && init?.method !== "POST") {
          return jsonResponse({
            item: createdInboxItem,
            allowed_statuses: ["new", "triaged", "in_progress", "completed"],
            comments: [],
            ai_executions: [],
            approvals: [],
            documents: [],
            recommendations: [],
            audit_events: [],
            source_event: null,
            anomaly: null,
            investigation: null,
          });
        }
        if (url.includes("/inbox/items")) {
          const items = createdInboxItem ? [createdInboxItem] : [];
          return jsonResponse({
            items,
            total: items.length,
            limit: 25,
            offset: 0,
            counts: { all: items.length, needs_attention: items.length },
            revision: items.length ? "test-revision" : "empty",
            generated_at: "2026-01-01T00:00:00Z",
          });
        }
        if (url.includes("/inbox/poll")) {
          return jsonResponse({
            revision: createdInboxItem ? "test-revision" : "empty",
            counts: { all: createdInboxItem ? 1 : 0, needs_attention: createdInboxItem ? 1 : 0 },
            latest_updated_at: null,
            generated_at: "2026-01-01T00:00:00Z",
          });
        }
        if (url.endsWith("/employees") || url.includes("/employees?")) {
          return jsonResponse([]);
        }
        if (url.endsWith("/work-items") && init?.method === "POST") {
          const body = JSON.parse(String(init.body)) as Record<string, unknown>;
          createdWorkItem = {
            id: "work-test",
            organization_id: "org-test",
            source: "manual",
            source_record_id: "manual-test",
            title: body.title,
            description: body.description ?? null,
            priority: body.priority,
            status: "new",
            category: body.category ?? null,
            assigned_employee_id: null,
            due_at: null,
            created_at: "2026-01-01T00:00:00Z",
          };
          return jsonResponse(createdWorkItem, 201);
        }
        if (url.includes("/work-items")) {
          return jsonResponse(createdWorkItem ? [createdWorkItem] : []);
        }
        if (url.includes("/approvals")) {
          return jsonResponse([]);
        }
        return jsonResponse({ error: { code: "not_found" } }, 404);
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders the operating shell and home dashboard", async () => {
    renderAt("/");

    expect(
      await screen.findByRole("heading", { name: "Good morning, Maya." }),
    ).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Primary navigation" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Unified Inbox/ })).toBeInTheDocument();
    expect(screen.getByText("Today's work")).toBeInTheDocument();
    expect(screen.getAllByText("Live API").length).toBeGreaterThan(0);
  });

  it("navigates from home to the unified inbox", async () => {
    const user = userEvent.setup();
    renderAt("/");

    await screen.findByRole("heading", { name: "Good morning, Maya." });
    await user.click(screen.getByRole("link", { name: /Unified Inbox/ }));

    expect(await screen.findByRole("heading", { name: "Unified Inbox" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "New work item" })).toBeInTheDocument();
  });

  it("captures a work item through the inbox dialog", async () => {
    const user = userEvent.setup();
    renderAt("/inbox");

    await screen.findByRole("heading", { name: "Unified Inbox" });
    await user.click(screen.getByRole("button", { name: "New work item" }));
    await user.type(screen.getByLabelText("Title"), "Compressor C spare sensor arrival check");
    await user.type(screen.getByLabelText("Description"), "Confirm the spare arrives before the afternoon shift.");
    await user.click(screen.getByRole("button", { name: "Create work item" }));

    expect(await screen.findByText("Compressor C spare sensor arrival check")).toBeInTheDocument();
    expect(screen.getByText("Work item created. The live queue will refresh.")).toBeInTheDocument();
  });
});
