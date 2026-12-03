import type { ApiErrorBody } from "./types";

export const DEFAULT_API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "/api/v1";

interface ApiErrorInit {
  status: number;
  code: string;
  details?: unknown;
  requestId?: string | null;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;
  readonly requestId: string | null;

  constructor(message: string, init: ApiErrorInit) {
    super(message);
    this.name = "ApiError";
    this.status = init.status;
    this.code = init.code;
    this.details = init.details ?? null;
    this.requestId = init.requestId ?? null;
  }
}

export interface ApiFetchOptions extends Omit<RequestInit, "signal"> {
  /** Abort the request after this many milliseconds. */
  timeoutMs?: number;
  /** HTTP statuses whose body should be returned instead of thrown. */
  allowStatuses?: number[];
  signal?: AbortSignal;
}

export function createApiClient(baseUrl: string) {
  const base = baseUrl.replace(/\/+$/, "");

  return async function apiFetch<T>(
    path: string,
    options: ApiFetchOptions = {},
  ): Promise<T> {
    const {
      timeoutMs = 15_000,
      allowStatuses = [],
      headers,
      signal,
      ...rest
    } = options;

    const controller = new AbortController();
    const abortFromCaller = () => controller.abort();
    signal?.addEventListener("abort", abortFromCaller);
    const timer = setTimeout(() => controller.abort(), timeoutMs);

    try {
      const response = await fetch(`${base}${path.startsWith("/") ? path : `/${path}`}`, {
        ...rest,
        credentials: "same-origin",
        headers: { Accept: "application/json", ...headers },
        signal: controller.signal,
      });

      const requestId = response.headers.get("X-Request-ID");
      const raw = await response.text();
      let payload: unknown = null;
      if (raw) {
        try {
          payload = JSON.parse(raw);
        } catch {
          if (response.ok) {
            throw new ApiError("The server returned an invalid response.", {
              status: response.status,
              code: "invalid_response",
              requestId,
            });
          }
        }
      }

      if (!response.ok && !allowStatuses.includes(response.status)) {
        const errorBody = payload as ApiErrorBody | null;
        throw new ApiError(
          errorBody?.error?.message ?? `Request failed with status ${response.status}.`,
          {
            status: response.status,
            code: errorBody?.error?.code ?? "http_error",
            details: errorBody?.error?.details,
            requestId: errorBody?.error?.request_id ?? requestId,
          },
        );
      }

      return payload as T;
    } catch (error) {
      if (error instanceof ApiError) {
        throw error;
      }
      if (error instanceof DOMException && error.name === "AbortError") {
        throw new ApiError("The request timed out.", {
          status: 0,
          code: "timeout",
          requestId: null,
        });
      }
      throw new ApiError("The API is unreachable.", {
        status: 0,
        code: "network_error",
        requestId: null,
      });
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener("abort", abortFromCaller);
    }
  };
}

export const apiFetch = createApiClient(DEFAULT_API_BASE_URL);
