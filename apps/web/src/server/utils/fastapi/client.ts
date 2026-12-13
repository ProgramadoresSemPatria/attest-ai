import type { z } from "zod";

import { ERROR_CODES } from "@/constants/errorCodes";

import {
  API_PREFIX,
  apiBaseUrl,
  isSessionCookie,
  parseCookieHeader,
  REQUEST_TIMEOUT_MS,
  requestTimeoutMs,
  refreshCookieValue,
} from "./config";
import {
  apiErrorFrom,
  BAD_RESPONSE,
  isTimeout,
  TIMED_OUT,
  UNAVAILABLE,
} from "./errors";

/**
 * What one browser request lends to the FastAPI calls it triggers: the allowlisted headers going
 * out, and the Set-Cookie headers coming back, which the route handler copies to its response.
 */
export interface ApiCallContext {
  forwardHeaders: Headers;
  setCookies: string[];
}

export interface ApiCall<T> {
  method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  path: `/${string}`;
  body?: unknown;
  schema: z.ZodType<T>;
}

const REFRESH_PATH = `${API_PREFIX}/auth/refresh`;
const refreshesInFlight = new Map<string, Promise<RefreshOutcome>>();

interface RefreshOutcome {
  ok: boolean;
  setCookies: string[];
}

/** The only way server code reaches FastAPI. Renews an expired access token once, then retries. */
export async function callApi<T>(ctx: ApiCallContext, call: ApiCall<T>): Promise<T> {
  return (await callApiWithStatus(ctx, call)).data;
}

/** `callApi`, plus the success status, for a route whose 200 and 201 mean different things. */
export async function callApiWithStatus<T>(
  ctx: ApiCallContext,
  call: ApiCall<T>,
): Promise<{ status: number; data: T }> {
  const response = await send(ctx, call);
  if (response.ok) return { status: response.status, data: await parse(response, call.schema) };

  const body: unknown = await response.json().catch(() => null);
  const error = apiErrorFrom(response.status, body);
  if (error.status === 401 && error.code === ERROR_CODES.UNAUTHENTICATED && call.path !== REFRESH_PATH) {
    if (await renewSession(ctx)) {
      const retried = await send(ctx, call);
      if (retried.ok) return { status: retried.status, data: await parse(retried, call.schema) };
      throw apiErrorFrom(retried.status, await retried.json().catch(() => null));
    }
  }
  throw error;
}

async function send<T>(ctx: ApiCallContext, call: ApiCall<T>): Promise<Response> {
  const base = apiBaseUrl();
  if (!base) {
    console.error("API_URL is not set on the web server.");
    throw UNAVAILABLE();
  }
  const headers = new Headers(ctx.forwardHeaders);
  headers.set("accept", "application/json");
  if (call.body === undefined) headers.delete("content-type");
  else headers.set("content-type", "application/json");

  let response: Response;
  try {
    response = await fetch(`${base}${call.path}`, {
      method: call.method,
      headers,
      body: call.body === undefined ? undefined : JSON.stringify(call.body),
      signal: AbortSignal.timeout(requestTimeoutMs(call.method, call.path)),
      cache: "no-store",
      redirect: "manual",
    });
  } catch (error) {
    throw isTimeout(error) ? TIMED_OUT() : UNAVAILABLE();
  }
  // Before the status check: FastAPI also sets or clears cookies on error answers.
  ctx.setCookies.push(...response.headers.getSetCookie());
  return response;
}

async function parse<T>(response: Response, schema: z.ZodType<T>): Promise<T> {
  const body: unknown = response.status === 204 ? undefined : await response.json().catch(() => null);
  const parsed = schema.safeParse(body);
  if (!parsed.success) {
    console.error(`FastAPI answered an unexpected shape (status ${response.status}).`);
    throw BAD_RESPONSE();
  }
  return parsed.data;
}

async function renewSession(ctx: ApiCallContext): Promise<boolean> {
  const cookieHeader = ctx.forwardHeaders.get("cookie") ?? "";
  const token = refreshCookieValue(cookieHeader);
  if (!token) return false;

  let inFlight = refreshesInFlight.get(token);
  if (!inFlight) {
    inFlight = requestRefresh(ctx).finally(() => refreshesInFlight.delete(token));
    refreshesInFlight.set(token, inFlight);
  }
  const outcome = await inFlight;
  ctx.setCookies.push(...outcome.setCookies);
  if (!outcome.ok) return false;

  // The retry, and the other calls of a tRPC batch, must carry the new tokens.
  ctx.forwardHeaders.set("cookie", withNewCookies(cookieHeader, outcome.setCookies));
  return true;
}

async function requestRefresh(ctx: ApiCallContext): Promise<RefreshOutcome> {
  const base = apiBaseUrl();
  if (!base) return { ok: false, setCookies: [] };
  const headers = new Headers(ctx.forwardHeaders);
  headers.delete("content-type");
  headers.set("accept", "application/json");
  try {
    const response = await fetch(`${base}${REFRESH_PATH}`, {
      method: "POST",
      headers,
      signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
      cache: "no-store",
      redirect: "manual",
    });
    return { ok: response.ok, setCookies: response.headers.getSetCookie() };
  } catch {
    return { ok: false, setCookies: [] };
  }
}

function withNewCookies(cookieHeader: string, setCookies: string[]): string {
  const jar = new Map(parseCookieHeader(cookieHeader));
  for (const setCookie of setCookies) {
    const [cookie] = parseCookieHeader(setCookie.split(";", 1)[0] ?? "");
    if (!cookie || !isSessionCookie(cookie[0])) continue;
    const [name, value] = cookie;
    // A cleared cookie comes back empty; drop it instead of forwarding an empty token.
    if (value === "" || value === '""') jar.delete(name);
    else jar.set(name, value);
  }
  return [...jar].map(([name, value]) => `${name}=${value}`).join("; ");
}
