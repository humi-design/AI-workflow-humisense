/**
 * Interim browser session adapter.
 *
 * The authentication slice will own the real login flow. Until then the shell can
 * use an access token placed in sessionStorage by that flow. Do not put tenant or
 * user identifiers here: the backend derives both from the signed token.
 */
export const ACCESS_TOKEN_KEY = "humisense.access_token";

export function getAccessToken(): string | null {
  if (typeof window === "undefined") {
    return null;
  }
  try {
    return window.sessionStorage.getItem(ACCESS_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function getAuthHeaders(): Record<string, string> {
  const token = getAccessToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export function setAccessToken(token: string | null): void {
  if (typeof window === "undefined") {
    return;
  }
  if (token) {
    window.sessionStorage.setItem(ACCESS_TOKEN_KEY, token);
  } else {
    window.sessionStorage.removeItem(ACCESS_TOKEN_KEY);
  }
}
