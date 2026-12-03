// @vitest-environment node
import { createServer, type Server } from "node:http";
import type { AddressInfo } from "node:net";

import { afterAll, beforeAll, describe, expect, it } from "vitest";

import { ApiError, createApiClient } from "./client";

let server: Server;
let baseUrl: string;
let lastAcceptHeader: string | undefined;

beforeAll(async () => {
  server = createServer((request, response) => {
    lastAcceptHeader = request.headers.accept;
    const path = new URL(request.url ?? "/", "http://localhost").pathname;
    const json = { "content-type": "application/json" };

    switch (path) {
      case "/ok":
        response.writeHead(200, { ...json, "X-Request-ID": "req-ok" });
        response.end(JSON.stringify({ value: 42 }));
        break;
      case "/degraded":
        response.writeHead(503, json);
        response.end(JSON.stringify({ status: "degraded" }));
        break;
      case "/error":
        response.writeHead(404, json);
        response.end(
          JSON.stringify({
            error: {
              code: "not_found",
              message: "Widget missing.",
              details: { widget_id: "w-1" },
              request_id: "req-error",
            },
          }),
        );
        break;
      case "/invalid":
        response.writeHead(200, { "content-type": "text/plain" });
        response.end("not-json");
        break;
      case "/slow":
        setTimeout(() => {
          response.writeHead(200, json);
          response.end(JSON.stringify({ slow: true }));
        }, 250);
        break;
      default:
        response.writeHead(404, json);
        response.end(JSON.stringify({ error: { code: "not_found" } }));
    }
  });

  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  baseUrl = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});

afterAll(async () => {
  await new Promise<void>((resolve, reject) => {
    server.close((error) => (error ? reject(error) : resolve()));
  });
});

describe("apiFetch", () => {
  it("returns parsed JSON and sends an Accept header", async () => {
    const apiFetch = createApiClient(baseUrl);
    const body = await apiFetch<{ value: number }>("/ok");
    expect(body).toEqual({ value: 42 });
    expect(lastAcceptHeader).toBe("application/json");
  });

  it("normalises paths without a leading slash", async () => {
    const apiFetch = createApiClient(baseUrl);
    await expect(apiFetch("/ok")).resolves.toEqual({ value: 42 });
  });

  it("throws a typed ApiError for error responses", async () => {
    const apiFetch = createApiClient(baseUrl);
    const error = await apiFetch("/error").catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    const apiError = error as ApiError;
    expect(apiError.status).toBe(404);
    expect(apiError.code).toBe("not_found");
    expect(apiError.message).toBe("Widget missing.");
    expect(apiError.details).toEqual({ widget_id: "w-1" });
    expect(apiError.requestId).toBe("req-error");
  });

  it("returns a 503 body when the status is allowed", async () => {
    const apiFetch = createApiClient(baseUrl);
    await expect(apiFetch("/degraded", { allowStatuses: [503] })).resolves.toEqual({
      status: "degraded",
    });
  });

  it("rejects a successful response that is not JSON", async () => {
    const apiFetch = createApiClient(baseUrl);
    const error = await apiFetch("/invalid").catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe("invalid_response");
  });

  it("times out slow requests", async () => {
    const apiFetch = createApiClient(baseUrl);
    const error = await apiFetch("/slow", { timeoutMs: 20 }).catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe("timeout");
  });

  it("reports an unreachable API", async () => {
    const apiFetch = createApiClient("http://127.0.0.1:1");
    const error = await apiFetch("/ok", { timeoutMs: 500 }).catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe("network_error");
  });
});
