import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  addInboxComment,
  assignInboxItem,
  fetchInboxDetail,
  fetchInboxItems,
  fetchInboxPoll,
  resolveInboxItem,
  setInboxStatus,
} from "./inbox";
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
  fetchMock.mockResolvedValue(
    jsonResponse({
      items: [],
      total: 0,
      limit: 25,
      offset: 0,
      counts: { all: 0 },
      revision: "empty",
      generated_at: "2026-01-01T00:00:00Z",
    }),
  );
  vi.stubGlobal("fetch", fetchMock);
  setAccessToken("test-token");
});

describe("Unified Inbox API client", () => {
  it("scopes the queue query and sends the verified bearer token", async () => {
    await fetchInboxItems({
      category: "awaiting_approval",
      q: "bearing temperature",
      source: "email",
      priority: "high",
      status: "awaiting_approval",
      assigned_employee_id: "me",
      sort: "priority",
      direction: "desc",
      limit: 10,
      offset: 20,
    });
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    const parsed = new URL(url, "https://example.test");
    expect(parsed.pathname).toBe("/api/v1/inbox/items");
    expect(parsed.searchParams.get("category")).toBe("awaiting_approval");
    expect(parsed.searchParams.get("q")).toBe("bearing temperature");
    expect(parsed.searchParams.get("source")).toBe("email");
    expect(parsed.searchParams.get("priority")).toBe("high");
    expect(parsed.searchParams.get("status")).toBe("awaiting_approval");
    expect(parsed.searchParams.get("assigned_employee_id")).toBe("me");
    expect(parsed.searchParams.get("sort")).toBe("priority");
    expect(parsed.searchParams.get("direction")).toBe("desc");
    expect(parsed.searchParams.get("limit")).toBe("10");
    expect(parsed.searchParams.get("offset")).toBe("20");
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer test-token");
    expect((init.headers as Record<string, string>)["X-Tenant-ID"]).toBeUndefined();
  });

  it("reads item detail, poll counts and mutations without a tenant header", async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse({ item: { item_id: "work-1" } }))
      .mockResolvedValueOnce(
        jsonResponse({ revision: "r1", counts: { all: 3 }, latest_updated_at: null }),
      )
      .mockResolvedValueOnce(jsonResponse({ item_id: "work-1" }))
      .mockResolvedValueOnce(jsonResponse({ item_id: "work-1" }))
      .mockResolvedValueOnce(jsonResponse({ item_id: "work-1" }))
      .mockResolvedValueOnce(jsonResponse({ id: "comment-1" }));

    await fetchInboxDetail("work_item", "work-1");
    await fetchInboxPoll();
    await assignInboxItem("work_item", "work-1", "employee-1");
    await setInboxStatus("work_item", "work-1", "in_progress", "Starting now");
    await resolveInboxItem("work_item", "work-1", "Calibrated");
    await addInboxComment("work_item", "work-1", "Please attach the readings.");

    const calls = fetchMock.mock.calls as Array<[string, RequestInit]>;
    expect(calls[0][0]).toBe("/api/v1/inbox/items/work_item/work-1");
    expect(calls[1][0]).toBe("/api/v1/inbox/poll");
    expect(calls[2][0]).toBe("/api/v1/inbox/items/work_item/work-1/assignment");
    expect(calls[2][1].method).toBe("PATCH");
    expect(JSON.parse(String(calls[2][1].body))).toEqual({
      assigned_employee_id: "employee-1",
    });
    expect(calls[3][0]).toBe("/api/v1/inbox/items/work_item/work-1/status");
    expect(JSON.parse(String(calls[3][1].body))).toEqual({
      status: "in_progress",
      note: "Starting now",
    });
    expect(calls[4][0]).toBe("/api/v1/inbox/items/work_item/work-1/resolve");
    expect(calls[5][0]).toBe("/api/v1/inbox/items/work_item/work-1/comments");
    for (const [, init] of calls) {
      expect((init.headers as Record<string, string>)["X-Tenant-ID"]).toBeUndefined();
      expect((init.headers as Record<string, string>).Authorization).toBe("Bearer test-token");
    }
  });
});
