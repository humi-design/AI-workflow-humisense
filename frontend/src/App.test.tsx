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
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: string | URL | Request, init?: RequestInit) => {
        const url = String(input);
        if (url.includes("/auth/refresh")) {
          return jsonResponse(authBundle);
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
    expect(screen.getAllByText("Demo data").length).toBeGreaterThan(0);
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
