import { type NextRequest, NextResponse } from "next/server";

import { ROUTES } from "@/constants/routes";
import { hasSessionCookie } from "@/server/utils/fastapi/config";
import { isCertificateId } from "@/utils/certificateVerification";

const VERIFY_PREFIX = `${ROUTES.VERIFY_CERTIFICATE}/`;

// A fixed page that never echoes the requested path. Answered here rather than by rewriting to the not-found
// route: that rewrite keeps the 404 for a page load but answers 400 to a client navigation (RSC request) and
// replaces `no-store` with a one-year `s-maxage`.
const NOT_FOUND_BODY =
  '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="robots" content="noindex">' +
  '<meta name="viewport" content="width=device-width, initial-scale=1"><title>Certificado não encontrado · attest.ai</title>' +
  '</head><body><main><h1>Certificado não encontrado</h1><p>O link de verificação está incompleto ou foi digitado errado.</p>' +
  '<p><a href="/">Ir para o attest.ai</a></p></main></body></html>';
const NOT_FOUND_HEADERS = {
  "cache-control": "no-store",
  "content-type": "text/html; charset=utf-8",
  "x-robots-tag": "noindex",
};

/**
 * - `/verify/<id>` is public: no session is needed or checked. An id that is not exactly 64 lowercase hex
 *   characters, as sent (still percent-encoded, never normalized), gets a real 404 here, before any
 *   rendering: with `cacheComponents`, `notFound()` inside the page would answer 200 with `noindex` once
 *   streaming started (BR-009). A well-formed id goes on to the page, which alone knows whether the
 *   certificate exists. The id is never logged.
 * - `/` without a session cookie redirects to `/login` (optimistic: FastAPI still decides on each call).
 */
export function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;
  if (pathname.startsWith(VERIFY_PREFIX)) {
    if (!isCertificateId(pathname.slice(VERIFY_PREFIX.length))) {
      return new NextResponse(NOT_FOUND_BODY, { status: 404, headers: NOT_FOUND_HEADERS });
    }
    // Every verification answer stays out of search results, whatever the page streams (BR-009).
    return NextResponse.next({ headers: { "x-robots-tag": "noindex, nofollow" } });
  }
  if (!hasSessionCookie(request.headers.get("cookie") ?? "")) {
    return NextResponse.redirect(new URL(ROUTES.LOGIN, request.url));
  }
  return NextResponse.next();
}

export const config = {
  // Literal values: Next reads the matcher statically at build time. `/verify/:path+` has no `missing`
  // condition, so client navigations (RSC requests) to a malformed id get the same 404.
  matcher: [{ source: "/", missing: [{ type: "header", key: "rsc" }] }, "/verify/:path+"],
};
