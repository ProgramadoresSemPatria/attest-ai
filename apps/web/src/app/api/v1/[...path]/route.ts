import { ERROR_CODES } from "@/constants/errorCodes";
import { API_PREFIX, apiBaseUrl, forwardedHeaders, requestTimeoutMs } from "@/server/utils/fastapi/config";
import {
  type ApiError,
  type ApiErrorBody,
  isTimeout,
  TIMED_OUT,
  UNAVAILABLE,
} from "@/server/utils/fastapi/errors";
import { isCertificateId } from "@/utils/certificateVerification";

/**
 * Same-origin pass-through to FastAPI's `/api/v1` for what tRPC does not cover (ADR 0005). The
 * browser never learns the API's address, and cookies stay first-party. It forwards only the
 * allowlisted headers, never follows a redirect and never reads a token: FastAPI decides every
 * answer, including the origin check on writes (BR-012).
 */

// Each path segment as Next decoded it. No `.`/`..` and no slash: the target stays under /api/v1.
const SAFE_SEGMENT = /^[A-Za-z0-9_~-][A-Za-z0-9._~-]*$/;

const MAX_BODY_BYTES = 1_000_000;

/**
 * FastAPI's public certificate verification read (BR-009): no login, so the visitor's session goes no
 * further than this server. Sent without the cookie, and no `Set-Cookie` comes back from it. Every other
 * route, and any other method on this path, keeps the session.
 */
function isAnonymousRead(method: string, path: string[]): boolean {
  return method === "GET" && path.length === 2 && path[0] === "certificate" && isCertificateId(path[1]);
}

// Hop-by-hop headers, headers fetch already consumed, cookies (copied one by one) and `server`.
const DROPPED_RESPONSE_HEADERS = new Set([
  "connection",
  "content-encoding",
  "content-length",
  "keep-alive",
  "server",
  "set-cookie",
  "transfer-encoding",
]);

async function proxy(req: Request, ctx: RouteContext<"/api/v1/[...path]">): Promise<Response> {
  const { path } = await ctx.params;
  if (!path.every((segment) => SAFE_SEGMENT.test(segment))) {
    return errorResponse(404, ERROR_CODES.NOT_FOUND, "Not found.");
  }
  const base = apiBaseUrl();
  if (!base) {
    console.error("API_URL is not set on the web server.");
    return fromApiError(UNAVAILABLE());
  }

  let body: ArrayBuffer | undefined;
  if (req.method !== "GET" && req.method !== "HEAD") {
    body = await req.arrayBuffer();
    if (body.byteLength > MAX_BODY_BYTES) {
      return errorResponse(413, ERROR_CODES.PAYLOAD_TOO_LARGE, "The request is too large.");
    }
  }

  const anonymous = isAnonymousRead(req.method, path);
  const headers = forwardedHeaders(req.headers);
  if (anonymous) headers.delete("cookie");

  const target = `${base}${API_PREFIX}/${path.map(encodeURIComponent).join("/")}${new URL(req.url).search}`;
  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method: req.method,
      headers,
      body,
      signal: AbortSignal.timeout(requestTimeoutMs(req.method, `/${path.join("/")}`)),
      cache: "no-store",
      redirect: "manual",
    });
  } catch (error) {
    return fromApiError(isTimeout(error) ? TIMED_OUT() : UNAVAILABLE());
  }

  const answerHeaders = new Headers();
  upstream.headers.forEach((value, name) => {
    if (!DROPPED_RESPONSE_HEADERS.has(name)) answerHeaders.set(name, value);
  });
  if (!anonymous) {
    for (const cookie of upstream.headers.getSetCookie()) answerHeaders.append("set-cookie", cookie);
  }
  answerHeaders.set("cache-control", "private, no-store");

  return new Response(upstream.body, { status: upstream.status, headers: answerHeaders });
}

function fromApiError(error: ApiError): Response {
  return errorResponse(error.status, error.code, error.message);
}

/** Same shape as FastAPI's own errors, so the browser handles one format. */
function errorResponse(status: number, code: string, message: string): Response {
  const body: ApiErrorBody = { error: { code, message } };
  return Response.json(body, { status, headers: { "cache-control": "private, no-store" } });
}

export { proxy as DELETE, proxy as GET, proxy as PATCH, proxy as POST, proxy as PUT };
