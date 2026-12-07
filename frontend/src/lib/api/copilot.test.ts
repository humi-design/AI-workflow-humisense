import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  approveCopilotAction,
  createCopilotAction,
  fetchCopilotContext,
  sendCopilotMessage,
  uploadCopilotKnowledge,
} from "./copilot";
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

describe("Industrial Copilot API client", () => {
  it("reads organization context with the verified bearer token only", async () => {
    await fetchCopilotContext();
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/v1/copilot/context");
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer test-token");
    expect((init.headers as Record<string, string>)["X-Tenant-ID"]).toBeUndefined();
    expect((init.headers as Record<string, string>)["X-Organization-ID"]).toBeUndefined();
  });

  it("sends an investigation message with a bounded asset scope", async () => {
    await sendCopilotMessage("conversation-1", {
      content: "Why did vibration increase?",
      asset_id: "machine-1",
    });
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/v1/copilot/conversations/conversation-1/messages");
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual({
      content: "Why did vibration increase?",
      asset_id: "machine-1",
    });
  });

  it("posts action drafts and approval decisions without trusting a header", async () => {
    await createCopilotAction({
      action_type: "inspection_request",
      title: "Inspect press",
      description: "Check the hydraulic press.",
    });
    const [draftUrl, draftInit] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(draftUrl).toBe("/api/v1/copilot/actions");
    expect((draftInit.headers as Record<string, string>)["X-Tenant-ID"]).toBeUndefined();

    await approveCopilotAction("action-1", { approve: true, note: "Reviewed" });
    const [approveUrl, approveInit] = fetchMock.mock.calls[1] as [string, RequestInit];
    expect(approveUrl).toBe("/api/v1/copilot/actions/action-1/approve");
    expect(JSON.parse(String(approveInit.body))).toEqual({ approve: true, note: "Reviewed" });
  });

  it("uploads knowledge as multipart without overriding the browser boundary", async () => {
    await uploadCopilotKnowledge(new File(["SOP"], "sop.txt", { type: "text/plain" }), {
      title: "SOP",
      document_kind: "manual",
    });
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/v1/copilot/knowledge");
    expect(init.body).toBeInstanceOf(FormData);
    expect((init.headers as Record<string, string>)["Content-Type"]).toBeUndefined();
  });
});
