/**
 * Browser session adapter.
 *
 * The access token is kept in memory only. The refresh token lives in an
 * HttpOnly cookie and is never readable by JavaScript. The CSRF token is
 * non-HttpOnly by design, but is also cached in memory for same-page requests.
 */
let accessToken: string | null = null;
let csrfToken: string | null = null;
let stepUpToken: string | null = null;


function readCookie(name: string): string | null {
  if (typeof document === "undefined") {
    return null;
  }
  const match = document.cookie
    .split(";")
    .map((part) => part.trim())
    .find((part) => part.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.slice(name.length + 1)) : null;
}

export function getAccessToken(): string | null {
  return accessToken;
}

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

export function getCsrfToken(): string | null {
  return csrfToken ?? readCookie("humisense_csrf");
}

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

export function getStepUpToken(): string | null {
  return stepUpToken;
}

export function setStepUpToken(token: string | null): void {
  stepUpToken = token;
}

export function getAuthHeaders(): Record<string, string> {
  const token = getAccessToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export function getCsrfHeaders(): Record<string, string> {
  const token = getCsrfToken();
  return token ? { "X-CSRF-Token": token } : {};
}
