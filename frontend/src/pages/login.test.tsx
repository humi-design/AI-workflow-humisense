import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "@/App";
import { QueryProvider } from "@/providers/query-provider";
import { ThemeProvider } from "@/providers/theme-provider";

const authBundle = {
  access_token: "",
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
    status: "active",
    mfa_required: false,
    archived_at: null,
    created_at: "2026-01-01T00:00:00Z",
  },
  memberships: [
    {
      id: "membership-test",
      organization_id: "org-test",
      organization_name: "North River Works",
      organization_slug: "north-river",
      user_id: "user-test",
      email: "maya.chen@northriver.example",
      full_name: "Maya Chen",
      status: "active",
      joined_at: "2026-01-01T00:00:00Z",
      roles: ["owner"],
      permissions: ["organization.read"],
    },
  ],
  roles: ["owner"],
  permissions: ["organization.read"],
  email_status: "pending",
  email_outbox_id: "outbox-test",
  mfa_enabled: false,
  mfa_enrollment_required: false,
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("sign-in flow", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("completes the MFA challenge before opening the workspace", async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: string | URL | Request) => {
        const url = String(input);
        if (url.includes("/auth/refresh")) {
          return json({ error: { code: "unauthorized", message: "No session." } }, 401);
        }
        if (url.includes("/auth/login")) {
          return json({
            mfa_required: true,
            mfa_token: "mfa-token-test",
            expires_in: 300,
            user: authBundle.user,
            organization: authBundle.organization,
            mfa_enrollment_required: false,
          });
        }
        if (url.includes("/auth/mfa/verify")) {
          return json(authBundle);
        }
        return json({ error: { code: "not_found" } }, 404);
      }),
    );
    window.history.pushState({}, "", "/login");
    render(
      <ThemeProvider>
        <QueryProvider>
          <App />
        </QueryProvider>
      </ThemeProvider>,
    );

    await user.type(await screen.findByLabelText("Email"), "maya.chen@northriver.example");
    await user.type(screen.getByLabelText("Password"), "correct-horse-battery");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByText("Two-step verification required")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Authentication code"), "123456");
    await user.click(screen.getByRole("button", { name: "Verify and sign in" }));

    expect(
      await screen.findByRole("heading", { name: "Good morning, Maya." }),
    ).toBeInTheDocument();
  });

  it("redirects unauthenticated visitors to sign in and opens the workspace", async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: string | URL | Request) => {
        const url = String(input);
        if (url.includes("/auth/refresh")) {
          return json({ error: { code: "unauthorized", message: "No session." } }, 401);
        }
        if (url.includes("/auth/login")) {
          return json(authBundle);
        }
        return json({ error: { code: "not_found" } }, 404);
      }),
    );
    window.history.pushState({}, "", "/inbox");
    render(
      <ThemeProvider>
        <QueryProvider>
          <App />
        </QueryProvider>
      </ThemeProvider>,
    );

    expect(await screen.findByRole("heading", { name: "Welcome back." })).toBeInTheDocument();
    await user.type(screen.getByLabelText("Email"), "maya.chen@northriver.example");
    await user.type(screen.getByLabelText("Password"), "correct-horse-battery");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(
      await screen.findByRole("heading", { name: "Good morning, Maya." }),
    ).toBeInTheDocument();
  });
});
