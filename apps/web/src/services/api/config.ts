import "server-only";

export const API_PREFIX = "/api/v1";
export const REQUEST_TIMEOUT_MS = 10_000;

export function apiBaseUrl(): string | null {
  const url = process.env.API_URL;
  return url ? url.replace(/\/+$/, "") : null;
}

/**
 * Request headers that may travel from the browser to FastAPI. An allowlist, so a client cannot
 * inject `authorization` or any other header the API might trust.
 * - `cookie` carries the session; FastAPI is the only one that reads it.
 * - `origin` lets FastAPI's origin check refuse cross-site writes (BR-012).
 * - `x-forwarded-for` / `x-real-ip` reach the API's per-IP limits only when uvicorn trusts this app.
 */
export const FORWARDED_REQUEST_HEADERS = [
  "accept",
  "accept-language",
  "content-type",
  "cookie",
  "origin",
  "user-agent",
  "x-forwarded-for",
  "x-real-ip",
] as const;

export function forwardedHeaders(source: Pick<Headers, "get">): Headers {
  const headers = new Headers();
  for (const name of FORWARDED_REQUEST_HEADERS) {
    const value = source.get(name);
    if (value) headers.set(name, value);
  }
  return headers;
}

const SESSION_COOKIE = /^(?:__Host-|__Secure-)?attest_(?:access|refresh)$/;
const REFRESH_COOKIE = /^(?:__Secure-)?attest_refresh$/;

export function isSessionCookie(name: string): boolean {
  return SESSION_COOKIE.test(name);
}

export function hasSessionCookie(cookieHeader: string): boolean {
  return parseCookieHeader(cookieHeader).some(([name]) => isSessionCookie(name));
}

export function refreshCookieValue(cookieHeader: string): string | null {
  const found = parseCookieHeader(cookieHeader).find(([name]) => REFRESH_COOKIE.test(name));
  return found ? found[1] : null;
}

export function parseCookieHeader(cookieHeader: string): Array<[string, string]> {
  const pairs: Array<[string, string]> = [];
  for (const part of cookieHeader.split(";")) {
    const eq = part.indexOf("=");
    if (eq > 0) pairs.push([part.slice(0, eq).trim(), part.slice(eq + 1).trim()]);
  }
  return pairs;
}
