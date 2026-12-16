import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ShellContext } from "@/components/layout/shell-context";
import { MiniAssistant } from "@/components/mini/mini-assistant";
import type { ApiInboxItem } from "@/lib/api/inbox";
import { setAccessToken } from "@/lib/api/session";
import { QueryProvider } from "@/providers/query-provider";
import { ThemeProvider } from "@/providers/theme-provider";

const now = new Date().toISOString();

const summary = {
  open_count: 6,
  resolved_count: 1,
  needs_attention_count: 4,
  awaiting_approval_count: 1,
  production_alert_count: 1,
  unread_notification_count: 1,
  notification_badge: 3,
  current_employee_id: "emp-1",
  last_updated_at: now,
  generated_at: now,
  revision: "rev-1",
  sources: [
    { key: "all", label: "All", available: true, count: 8 },
    { key: "email", label: "Email", available: true, count: 1 },
    { key: "teams", label: "Teams", available: true, count: 1 },
    { key: "slack", label: "Slack", available: true, count: 1 },
    { key: "whatsapp", label: "WhatsApp", available: true, count: 1 },
    { key: "production", label: "Production", available: true, count: 1 },
    { key: "ai_workforce", label: "AI Workforce", available: true, count: 1 },
  ],
};

function item(overrides: Partial<ApiInboxItem>): ApiInboxItem {
  return {
    id: "item-1",
    item_type: "work_item",
    item_id: "wi-1",
    categories: ["all", "needs_attention"],
    primary_category: "needs_attention",
    title: "Work item",
    source: "email",
    source_label: "Email",
    sender: "Ada Operator",
    sender_email: null,
    received_at: now,
    context: "Please review the line status.",
    priority: "normal",
    assigned_employee_id: null,
    assigned_employee_name: null,
    status: "new",
    ai_status: null,
    due_at: null,
    next_recommended_action: "Review the item.",
    original_source_reference: null,
    work_item_id: "wi-1",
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
    updated_at: now,
    metadata_json: {},
    ...overrides,
  };
}

const emailItem = item({
  id: "email-item",
  item_id: "wi-email",
  work_item_id: "wi-email",
  title: "Email work",
  source: "email",
  source_label: "Email",
  priority: "urgent",
});

const productionItem = item({
  id: "production-item",
  item_id: "wi-production",
  work_item_id: "wi-production",
  title: "Industrial alert work",
  source: "industrial_alert",
  source_label: "Industrial alert",
  priority: "high",
  anomaly_id: "anomaly-1",
});

const approvalItem = item({
  id: "approval-item",
  item_type: "task",
  item_id: "task-approval",
  title: "Approve line restart",
  source: "ai_task",
  source_label: "AI task",
  work_item_id: null,
  task_id: "task-approval",
  approval_id: "approval-1",
  approval_status: "pending",
  status: "awaiting_approval",
  primary_category: "awaiting_approval",
});

const notifications = {
  unread_count: 2,
  generated_at: now,
  items: [
    {
      id: "notification-1",
      kind: "approval",
      title: "Approval needed: Approve line restart",
      detail: "A pending approval needs review.",
      href: "/inbox?item=task:task-approval",
      unread: true,
      created_at: now,
      entity_type: "task",
      entity_id: "task-approval",
      notification_id: "notif-1",
    },
    {
      id: "notification-2",
      kind: "production_alert",
      title: "Bearing temperature high",
      detail: "Temperature is above the line threshold.",
      href: "/inbox?item=work_item:wi-production",
      unread: true,
      created_at: now,
      entity_type: "work_item",
      entity_id: "wi-production",
      notification_id: null,
    },
  ],
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function emptyResponse(): Response {
  return new Response(null, { status: 204 });
}

function renderMini() {
  const openCompanion = vi.fn();
  render(
    <MemoryRouter>
      <ThemeProvider>
        <QueryProvider>
          <ShellContext.Provider
            value={{
              organization: { id: "org-1", name: "Test Org", slug: "test-org" },
              organizations: [{ id: "org-1", name: "Test Org", slug: "test-org" }],
              setOrganization: vi.fn(),
              openSearch: vi.fn(),
              openNotifications: vi.fn(),
              openCompanion,
              closeCompanion: vi.fn(),
            }}
          >
            <MiniAssistant organizationId="org-1" userId="user-1" />
          </ShellContext.Provider>
        </QueryProvider>
      </ThemeProvider>
    </MemoryRouter>,
  );
  return { openCompanion };
}

describe("Humisense Mini", () => {
  let calls: Array<{ url: string; method: string; body: unknown }>;

  beforeEach(() => {
    window.localStorage.clear();
    setAccessToken("test-token");
    calls = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: string | URL | Request, init?: RequestInit) => {
        const url = new URL(String(input), "http://localhost");
        const method = init?.method ?? "GET";
        const body = init?.body ? JSON.parse(String(init.body)) : null;
        calls.push({ url: `${url.pathname}${url.search}`, method, body });
        const path = url.pathname;

        if (path.endsWith("/mini/summary")) return jsonResponse(summary);
        if (path.endsWith("/mini/notifications")) return jsonResponse(notifications);
        if (path.endsWith("/inbox/poll")) {
          return jsonResponse({
            revision: "rev-1",
            counts: { all: 8, completed: 1 },
            source_counts: { email: 1, industrial_alert: 1 },
            status_counts: { new: 3, completed: 1 },
            current_employee_id: "emp-1",
            latest_updated_at: now,
            generated_at: now,
          });
        }
        if (path.endsWith("/inbox/items")) {
          const group = url.searchParams.get("source_group");
          if (group === "production") return jsonResponse({ items: [productionItem], total: 1, limit: 20, offset: 0 });
          if (group === "email") return jsonResponse({ items: [emailItem], total: 1, limit: 20, offset: 0 });
          return jsonResponse({
            items: [emailItem, productionItem, approvalItem],
            total: 3,
            limit: 20,
            offset: 0,
          });
        }
        if (path.endsWith("/assignment") && method === "PATCH") {
          return jsonResponse({ ...emailItem, assigned_employee_id: "emp-1", assigned_employee_name: "Ada Operator" });
        }
        if (path.endsWith("/resolve") && method === "POST") {
          return jsonResponse({ ...emailItem, status: "completed" });
        }
        if (path.endsWith("/companion/conversations") && method === "POST") {
          return jsonResponse({
            id: "conv-1",
            organization_id: "org-1",
            title: "Mini conversation",
            status: "active",
            context_refs: [],
            retention_days: 30,
            message_count: 0,
            last_message_at: null,
            created_at: now,
            updated_at: now,
          });
        }
        if (path.endsWith("/companion/conversations/conv-1/messages") && method === "POST") {
          return jsonResponse({
            conversation: { id: "conv-1" },
            messages: [
              { id: "m1", role: "user", content: "Summarize" },
              {
                id: "m2",
                role: "assistant",
                content: "Three items need attention.",
                citations: [{ citation_id: "c1" }],
                used_llm: true,
              },
            ],
            citations: [],
            context_sections: [],
            warnings: [],
          });
        }
        if (path.endsWith("/companion/conversations/conv-1/handoff") && method === "POST") {
          return jsonResponse({
            type: "task",
            status: "created",
            conversation_id: "conv-1",
            task_id: "task-new",
            run_id: null,
            approval_id: null,
            investigation_id: null,
            requires_approval: false,
            message: "Task created from Mini.",
          });
        }
        if (path.includes("/notifications/notif-1") && method === "PATCH") {
          return emptyResponse();
        }
        return jsonResponse([]);
      }),
    );
  });

  afterEach(() => {
    setAccessToken(null);
    window.localStorage.clear();
    vi.unstubAllGlobals();
  });

  it("opens from the launcher, renders counts and filters work by source", async () => {
    const user = userEvent.setup();
    renderMini();

    expect(screen.queryByRole("region", { name: "Humisense Mini" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Open Humisense Mini" }));

    const panel = screen.getByRole("region", { name: "Humisense Mini" });
    expect(panel).toHaveClass("inset-x-3");
    expect(panel).toHaveClass("sm:w-[26rem]");
    expect(screen.getByRole("heading", { name: "Humisense Mini" })).toBeInTheDocument();
    expect(screen.getAllByText("6").length).toBeGreaterThan(0);
    expect(screen.getByText("open")).toBeInTheDocument();
    expect(screen.getByText("resolved")).toBeInTheDocument();
    expect(await screen.findByText("Email work")).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Filter work by source" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Production/ }));
    expect(await screen.findByText("Industrial alert work")).toBeInTheDocument();
    expect(screen.queryByText("Email work")).not.toBeInTheDocument();
    expect(calls.some((call) => call.url.includes("source_group=production"))).toBe(true);
  });

  it("supports assign-to-me, resolve and AI quick actions", async () => {
    const user = userEvent.setup();
    const { openCompanion } = renderMini();
    await user.click(screen.getByRole("button", { name: "Open Humisense Mini" }));

    const emailCard = await screen.findByRole("article", { name: "Email work" });
    await user.click(within(emailCard).getByRole("button", { name: "Assign to me" }));
    expect(await screen.findByText(/Assigned “Email work” to you/)).toBeInTheDocument();
    expect(calls.some((call) => call.url.includes("/assignment") && call.method === "PATCH")).toBe(true);

    await user.click(within(emailCard).getByRole("button", { name: "Mark resolved" }));
    expect(await screen.findByText(/Resolved “Email work”/)).toBeInTheDocument();
    expect(calls.some((call) => call.url.includes("/resolve") && call.method === "POST")).toBe(true);

    await user.click(within(emailCard).getByRole("button", { name: "Ask AI" }));
    expect(openCompanion).toHaveBeenCalledWith(
      expect.objectContaining({ type: "work_item", id: "wi-email", label: "Email work" }),
    );
  });

  it("shows actionable notifications and opens a compact AI conversation", async () => {
    const user = userEvent.setup();
    renderMini();
    await user.click(screen.getByRole("button", { name: "Open Humisense Mini" }));

    await user.click(screen.getByRole("tab", { name: /Notifications/ }));
    expect(await screen.findByText("Approval needed: Approve line restart")).toBeInTheDocument();
    expect(screen.getByText("Bearing temperature high")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Approval needed/ }));
    await waitFor(() =>
      expect(calls.some((call) => call.url.includes("/notifications/notif-1") && call.method === "PATCH")).toBe(true),
    );

    await user.click(screen.getByRole("button", { name: "Open Humisense Mini" }));
    await user.click(screen.getByRole("tab", { name: /Work/ }));
    await user.click(screen.getByRole("button", { name: "Summarize work" }));
    expect(await screen.findByText("Three items need attention.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open full conversation" })).toBeEnabled();

    await user.click(screen.getByRole("button", { name: "Create task" }));
    await user.type(screen.getByLabelText("Task title"), "Replace bearing");
    await user.click(screen.getByRole("button", { name: "Create task from Mini" }));
    expect(await screen.findByText("Task created from Mini.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open task" })).toBeInTheDocument();
  });

  it("persists a configurable keyboard shortcut and shows a mobile-safe layout", async () => {
    const user = userEvent.setup();
    renderMini();
    await user.click(screen.getByRole("button", { name: "Open Humisense Mini" }));
    await user.click(screen.getByRole("button", { name: "Mini settings" }));

    expect(screen.getByRole("dialog", { name: "Mini settings" })).toBeInTheDocument();
    const recorder = screen.getByRole("button", { name: "Record Mini keyboard shortcut" });
    await user.click(recorder);
    fireEvent.keyDown(recorder, { key: "m", ctrlKey: true, shiftKey: true });
    expect(recorder).toHaveTextContent("Ctrl/⌘ + Shift + M");
    await user.click(screen.getByRole("button", { name: "Save preferences" }));

    fireEvent.keyDown(document, { key: "m", ctrlKey: true, shiftKey: true });
    expect(screen.queryByRole("region", { name: "Humisense Mini" })).not.toBeInTheDocument();
    fireEvent.keyDown(document, { key: "m", ctrlKey: true, shiftKey: true });
    expect(screen.getByRole("region", { name: "Humisense Mini" })).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("region", { name: "Humisense Mini" })).not.toBeInTheDocument();
    expect(JSON.parse(window.localStorage.getItem("humisense:mini:org-1:user-1") ?? "{}")).toMatchObject({
      shortcut: "mod+shift+m",
    });
  });
});
