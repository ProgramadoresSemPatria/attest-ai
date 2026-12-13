import "server-only";

export const API_PREFIX = "/api/v1";
// How long the web waits for FastAPI. Mirrored in the API (`presentation/api/ai_deadline.py`): an interview
// step fits in 8 s of the default 10 s. Five routes do more and get longer waits: generation (one AI call of up
// to about 100 s, then the answer key checked in the sandbox), one run of a part (a sandbox opened, then up to
// 15 s per visible test), submission (every answered part's tests, then the first question), and the grade and
// the feedback (60 s of AI: a stalled provider, then the other one).
// `{id}` stands for the assessment's id.
export const REQUEST_TIMEOUT_MS = 10_000;
export const LONG_REQUEST_TIMEOUTS_MS: Readonly<Record<string, number>> = {
  "POST /challenge/generate": 150_000,
  "POST /challenge/execute": 60_000,
  "POST /challenge/submit": 60_000,
  "POST /assessment/{id}/report": 70_000,
  "POST /assessment/{id}/feedback": 70_000,
};

/** The wait for one call; `path` with or without the `/api/v1` prefix, without a query string. */
export function requestTimeoutMs(method: string, path: string): number {
  const route = (path.startsWith(API_PREFIX) ? path.slice(API_PREFIX.length) : path).replace(
    /^\/assessment\/[^/]+\//,
    "/assessment/{id}/",
  );
  return LONG_REQUEST_TIMEOUTS_MS[`${method.toUpperCase()} ${route}`] ?? REQUEST_TIMEOUT_MS;
}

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
