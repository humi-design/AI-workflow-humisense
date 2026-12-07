import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CompanionConversation } from "@/components/companion/companion-conversation";
import { setAccessToken } from "@/lib/api/session";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("CompanionConversation", () => {
  beforeEach(() => {
    setAccessToken("test-token");
  });

  afterEach(() => {
    setAccessToken(null);
    vi.unstubAllGlobals();
  });

  it("sends the prompt to the provider-neutral completion endpoint", async () => {
    const fetchMock = vi.fn(async () =>
      jsonResponse({
        provider: "groq",
        model: "llama-3.3-70b-versatile",
        content: "Two approvals are waiting.",
        usage: { prompt_tokens: 10, completion_tokens: 5, total_tokens: 15 },
        cost_micros: 0,
        finish_reason: "stop",
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    render(<CompanionConversation contextLabel="2 open work items" />);
    await user.type(screen.getByLabelText("Message the AI Companion"), "What is pending?");
    await user.click(screen.getByRole("button", { name: "Send message" }));

    expect(await screen.findByText("Two approvals are waiting.")).toBeInTheDocument();
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(String(url)).toContain("/ai/complete");
    expect(init.method).toBe("POST");
    const body = JSON.parse(String(init.body)) as { messages: Array<{ content: string }> };
    expect(body.messages.at(-1)?.content).toBe("What is pending?");
  });
});
