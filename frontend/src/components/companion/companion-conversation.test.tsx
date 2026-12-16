import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CompanionConversation } from "@/components/companion/companion-conversation";
import type { CompanionConversation as CompanionConversationRecord, CompanionConversationDetail } from "@/lib/api/companion";
import { setAccessToken } from "@/lib/api/session";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const conversation: CompanionConversationRecord = {
  id: "conversation-1",
  organization_id: "org-1",
  created_by_user_id: "user-1",
  title: "Pump question",
  status: "open",
  context_refs: [{ type: "machine", id: "machine-1", label: "Pump P-101" }],
  retention_days: 90,
  message_count: 2,
  last_message_at: "2026-12-16T09:00:00",
  created_at: "2026-12-16T09:00:00",
  updated_at: "2026-12-16T09:00:00",
};

const detail: CompanionConversationDetail = {
  conversation,
  messages: [
    {
      id: "message-1",
      organization_id: "org-1",
      conversation_id: "conversation-1",
      sender_user_id: "user-1",
      sequence: 1,
      role: "user",
      content: "What should I check?",
      token_count: null,
      metadata_json: {},
      citations: [],
      context_refs: [{ type: "machine", id: "machine-1", label: "Pump P-101" }],
      provider: null,
      model: null,
      used_llm: false,
      created_at: "2026-12-16T09:00:00",
    },
    {
      id: "message-2",
      organization_id: "org-1",
      conversation_id: "conversation-1",
      sender_user_id: null,
      sequence: 2,
      role: "assistant",
      content: "Inspect the coupling and bearing.",
      token_count: 0,
      metadata_json: {},
      citations: [
        {
          citation_id: "C1",
          source_type: "machine",
          source_id: "machine-1",
          title: "Pump P-101",
          excerpt: "Inspect the coupling.",
          metadata: {},
          synthetic: false,
          retrieved_at: "2026-12-16T09:00:00",
        },
      ],
      context_refs: [{ type: "machine", id: "machine-1", label: "Pump P-101" }],
      provider: null,
      model: null,
      used_llm: false,
      created_at: "2026-12-16T09:00:00",
    },
  ],
  citations: [
    {
      citation_id: "C1",
      source_type: "machine",
      source_id: "machine-1",
      title: "Pump P-101",
      excerpt: "Inspect the coupling.",
      metadata: {},
      synthetic: false,
      retrieved_at: "2026-12-16T09:00:00",
    },
  ],
  context_sections: [{ name: "reference:machine", status: "ok", count: 1, detail: null }],
  warnings: [],
};

describe("CompanionConversation", () => {
  beforeEach(() => {
    setAccessToken("test-token");
  });

  afterEach(() => {
    setAccessToken(null);
    vi.unstubAllGlobals();
  });

  it("persists the thread, sends context references and renders citations", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/companion/conversations")) {
        return jsonResponse(conversation, 201);
      }
      if (url.endsWith("/companion/conversations/conversation-1/messages")) {
        return jsonResponse(detail);
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    render(
      <CompanionConversation
        contextLabel="Pump P-101"
        contextRef={{ type: "machine", id: "machine-1", label: "Pump P-101" }}
      />,
    );
    await user.type(screen.getByLabelText("Message the AI Companion"), "What should I check?");
    await user.click(screen.getByRole("button", { name: "Send message" }));

    expect(await screen.findByText("Inspect the coupling and bearing.")).toBeInTheDocument();
    expect(screen.getByText("1 source")).toBeInTheDocument();

    const [createUrl, createInit] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(createUrl).toContain("/companion/conversations");
    expect(createInit.method).toBe("POST");
    const createBody = JSON.parse(String(createInit.body)) as {
      context_refs: Array<{ type: string; id: string }>;
    };
    expect(createBody.context_refs[0]).toMatchObject({ type: "machine", id: "machine-1" });

    const [sendUrl, sendInit] = fetchMock.mock.calls[1] as unknown as [string, RequestInit];
    expect(sendUrl).toContain("/companion/conversations/conversation-1/messages");
    const sendBody = JSON.parse(String(sendInit.body)) as {
      content: string;
      context_refs: Array<{ type: string; id: string }>;
    };
    expect(sendBody.content).toBe("What should I check?");
    expect(sendBody.context_refs[0]).toMatchObject({ type: "machine", id: "machine-1" });
  });
});
