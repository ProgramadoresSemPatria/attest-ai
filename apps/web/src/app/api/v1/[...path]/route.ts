import { ERROR_CODES } from "@/constants/errorCodes";
import { API_PREFIX, apiBaseUrl, forwardedHeaders, REQUEST_TIMEOUT_MS } from "@/server/utils/fastapi/config";
import {
  type ApiError,
  type ApiErrorBody,
  isTimeout,
  TIMED_OUT,
  UNAVAILABLE,
} from "@/server/utils/fastapi/errors";

/**
 * Same-origin pass-through to FastAPI's `/api/v1` for what tRPC does not cover (ADR 0005). The
 * browser never learns the API's address, and cookies stay first-party. It forwards only the
 * allowlisted headers, never follows a redirect and never reads a token: FastAPI decides every
 * answer, including the origin check on writes (BR-012).
 */

// Each path segment as Next decoded it. No `.`/`..` and no slash: the target stays under /api/v1.
const SAFE_SEGMENT = /^[A-Za-z0-9_~-][A-Za-z0-9._~-]*$/;

const MAX_BODY_BYTES = 1_000_000;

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

  const target = `${base}${API_PREFIX}/${path.map(encodeURIComponent).join("/")}${new URL(req.url).search}`;
  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method: req.method,
      headers: forwardedHeaders(req.headers),
      body,
      signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
      cache: "no-store",
      redirect: "manual",
    });
  } catch (error) {
    return fromApiError(isTimeout(error) ? TIMED_OUT() : UNAVAILABLE());
  }

  const headers = new Headers();
  upstream.headers.forEach((value, name) => {
    if (!DROPPED_RESPONSE_HEADERS.has(name)) headers.set(name, value);
  });
  for (const cookie of upstream.headers.getSetCookie()) headers.append("set-cookie", cookie);
  headers.set("cache-control", "private, no-store");

  return new Response(upstream.body, { status: upstream.status, headers });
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
