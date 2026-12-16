import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { QueryProvider } from "@/providers/query-provider";
import { ThemeProvider } from "@/providers/theme-provider";

import { MemoryPage } from "./memory";

const record = {
  id: "memory-1",
  organization_id: "org-1",
  memory_type: "machine_history",
  title: "Bearing replacement on press 7",
  content: "The bearing was replaced after a rising vibration trend.",
  summary: "Bearing replacement",
  source: "manual",
  source_id: null,
  source_reference: null,
  document_id: null,
  knowledge_record_id: null,
  access_scope: "organization",
  department_id: null,
  owner_user_id: null,
  created_by_user_id: "user-1",
  verified_by_user_id: null,
  verification_status: "unverified",
  verification_note: null,
  is_ai_generated: false,
  version: 1,
  content_hash: "a".repeat(64),
  duplicate_of_id: null,
  tags: ["bearing", "vibration"],
  metadata_json: { chunk_count: 1, embedding_model: "local-hash-v1:384" },
  retention_until: null,
  last_verified_at: null,
  chunk_count: 1,
  feedback_count: 0,
  created_at: "2026-12-16T08:00:00",
  updated_at: "2026-12-16T08:00:00",
};

const detail = {
  ...record,
  versions: [
    {
      id: "version-1",
      version: 1,
      title: record.title,
      content: record.content,
      summary: record.summary,
      source_reference: null,
      change_reason: "created",
      created_by_user_id: "user-1",
      created_at: record.created_at,
    },
  ],
  feedback: [],
  chunks: [],
  learning_events: [],
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Organizational memory page", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: string | URL | Request) => {
        const url = String(input);
        if (url.includes("/memory/stats")) {
          return jsonResponse({
            total: 1,
            verified: 0,
            unverified: 1,
            outdated: 0,
            incorrect: 0,
            feedback_open: 0,
            by_type: { machine_history: 1 },
            by_source: { manual: 1 },
          });
        }
        if (url.includes("/memory/records/memory-1/feedback")) {
          return jsonResponse(
            {
              id: "feedback-1",
              memory_record_id: record.id,
              user_id: "user-1",
              feedback_type: "confirm",
              note: null,
              corrected_title: null,
              corrected_content: null,
              corrected_summary: null,
              status: "applied",
              metadata_json: {},
              created_at: record.created_at,
            },
            201,
          );
        }
        if (url.includes("/memory/records/memory-1")) {
          return jsonResponse(detail);
        }
        if (url.includes("/memory/search")) {
          return jsonResponse({
            query: "",
            mode: "hybrid",
            total: 1,
            results: [
              {
                record,
                chunk: record.content,
                section: null,
                score: 0.9,
                keyword_score: 1,
                semantic_score: 0.8,
                source_rank: 0.1,
                citation: "memory:memory-1",
                mode: "hybrid",
              },
            ],
          });
        }
        return jsonResponse([]);
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders the memory list and opens a record with versions", async () => {
    const user = userEvent.setup();
    render(
      <ThemeProvider>
        <QueryProvider>
          <MemoryPage />
        </QueryProvider>
      </ThemeProvider>,
    );

    expect(
      await screen.findByRole("heading", { name: "Organizational memory" }),
    ).toBeInTheDocument();
    expect(await screen.findByText("Bearing replacement on press 7")).toBeInTheDocument();
    expect(screen.getAllByText("1").length).toBeGreaterThan(0);

    await user.click(screen.getByText("Bearing replacement on press 7"));
    expect(
      await screen.findByText("The bearing was replaced after a rising vibration trend."),
    ).toBeInTheDocument();
    expect(await screen.findByText("Version 1")).toBeInTheDocument();
    expect(screen.getByText("No feedback yet.")).toBeInTheDocument();
  });

  it("records confirmation feedback", async () => {
    const user = userEvent.setup();
    render(
      <ThemeProvider>
        <QueryProvider>
          <MemoryPage />
        </QueryProvider>
      </ThemeProvider>,
    );

    await user.click(await screen.findByText("Bearing replacement on press 7"));
    await user.click(await screen.findByRole("button", { name: "Confirm" }));

    await waitFor(() => {
      const calls = vi.mocked(fetch).mock.calls.map(([input]) => String(input));
      expect(calls.some((url) => url.includes("/memory/records/memory-1/feedback"))).toBe(true);
    });
  });
});
