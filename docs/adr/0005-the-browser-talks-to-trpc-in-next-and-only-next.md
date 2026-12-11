---
status: accepted
date: 2026-12-07
type: software
---

# ADR 0005: The browser talks to tRPC in Next, and only Next calls FastAPI

## Context

The web needs typed calls to the API, and some calls will carry data the browser must not shape on its own (BR-004: results and scores come from the server). The obvious option, the browser calling FastAPI directly, needs CORS on the API, exposes the API URL and leaves the front end without end-to-end types.

## Decision

- The browser calls only tRPC procedures at `/api/trpc` (`apps/web/src/app/api/trpc/[trpc]/route.ts`), through TanStack Query (`apps/web/src/trpc/client.tsx`).
- Procedures live in `apps/web/src/server/api/routers/` and call FastAPI through `apps/web/src/server/utils/fastapi/client.ts`, which is server-only, reads `API_URL` from the environment and sets a timeout.
- Every FastAPI response is parsed with a zod schema before a procedure returns it; the error detail is logged on the server and never forwarded.

## Rejected alternatives

- **Browser calls FastAPI directly with a generated OpenAPI client.** One hop fewer and no mirrored procedures, but needs CORS on the API, exposes its URL and lets the browser reach every route.
- **Next Server Actions instead of tRPC.** No extra library, but no TanStack Query cache, retries or typed query keys on the client.

## Consequences

- Every call makes one extra hop (browser → Next → FastAPI), and each API route needs a mirrored procedure.
- If FastAPI is down, procedures answer a controlled error state (the health procedure answers `unavailable`) instead of the raw failure.
- If `API_URL` is missing, every procedure fails at request time, loudly in the server log; the build does not catch it.

## Amendment (tRPC removed before any feature used it, 2026-12-07)

The setup above was installed and then removed; this ADR stays `proposed`, not adopted. For the hackathon scope it costs more than it gives: there is no login and no secret in the front end (the AI keys live only in FastAPI), every endpoint would need a mirrored procedure and a zod copy of its Pydantic schema, FastAPI would see the Next server's IP instead of the candidate's (BR-010 would depend on trusting `X-Forwarded-For`), and the interview gets one extra hop. TanStack Query stayed in the web.

Revisit when candidate login arrives (D-02) or the front end needs a secret. Until then, how the web calls FastAPI is open; the leading option is calling it directly with CORS limited to the web origin and types generated from FastAPI's OpenAPI.

## Amendment (adopted with login, 2026-12-08)

Login arrived (BR-011 to BR-013, ADR 0006), which is the trigger the amendment above named. The web is now a BFF in front of FastAPI and this ADR is accepted, with these changes to the decision:

- **FastAPI stays the only owner of auth.** Next never reads, stores or signs a token: it forwards the session cookies to FastAPI and copies FastAPI's `Set-Cookie` headers back. When FastAPI answers 401 `UNAUTHENTICATED`, the server-side client calls the refresh route once and retries (`apps/web/src/server/utils/fastapi/client.ts`). Concurrent calls holding the same refresh token share one refresh inside a web instance, because a reused token ends the login family.
- **Allowlisted headers only** go to FastAPI (`apps/web/src/server/utils/fastapi/config.ts`): cookie, origin (FastAPI's origin check still applies to writes), accept, content type, language, user agent and the forwarded client IP.
- **Proxy for what tRPC does not cover.** `/api/v1/*` on the web forwards to FastAPI's `/api/v1/*` with the same header allowlist, no redirects followed, a timeout, a body cap and `Cache-Control: private, no-store` (`apps/web/src/app/api/v1/[...path]/route.ts`). The browser never learns the API's address.
- **Server cache in Redis, not in Next.** Public answers that are the same for every visitor (health now, the certificate summary later) are cached in Redis with a TTL, under keys that start with `web:` (`apps/web/src/server/utils/fastapi/cache.ts`). The cached call goes out with no cookie, so a logged-in answer can never be stored. It fails open: the data is public and not critical. Shared by every web instance, unlike Next's in-memory `use cache`.
- **Schemas:** every input and FastAPI answer has a zod schema named `XxxSchema`, with its type exported as `type Xxx = z.infer<typeof XxxSchema>`.

### Rejected in this amendment

- **Next's `use cache`.** No extra service, but each instance keeps its own copy, so instances disagree until each one expires, and a redeploy starts cold.
- **A Next rewrite of `/api/*` to FastAPI (the D-06 recommendation).** One hop fewer, but no typed procedures and no place to renew an expired access token before the call fails.

### Consequences of the amendment

- The refresh cookie's path is `/api` (ADR 0006), so it reaches `/api/trpc` and the proxy; pages never receive it.
- FastAPI sees the web server's IP unless uvicorn trusts the web through `--proxy-headers` and `--forwarded-allow-ips`; until then the per-IP limits count the web, not the candidate.
- Two web instances can still refresh the same token at the same time; one of them ends the login. Rare (the access token lasts 60 minutes), and the candidate logs in again.
- The web needs `API_URL`, and `REDIS_URL` for the cache (optional: without it every read goes to FastAPI).

## Amendment (2026-12-10: certificate verification answers are never stored by HTTP caches)

The public `GET /api/v1/certificate/{certificate_hash}` (BR-009, ADR 0004) is the first public read whose answer can stop being true. The amendment above named "the certificate summary later" as a candidate for the Redis public read cache; this amendment says why verification answers are not stored for now, at the HTTP layer and in the BFF, and what stays open.

- **Every answer the route produces is `Cache-Control: no-store`:** 200 `valid` with the six BR-009 fields, 200 `invalid` with none, 404 `NOT_FOUND` for an unknown, malformed or deleted identifier, 503 when no database is configured, and the generic 500 of an unhandled error. The router dependency sets the header and marks the request (`mark_no_store` in `apps/api/src/presentation/api/errors.py`), so the error handlers and the crash middleware (`apps/api/src/presentation/middleware/unhandled_errors.py`) add it to their answers too; the 404 the route builds itself sets it again (`apps/api/src/presentation/api/v1/certificate.py`). A 404 needs it as much as a 200: RFC 9111 lets a cache store a 404 by default.
- **Why: a verification answer describes storage when it was read.** The hash proves the stored record matches the identifier (ADR 0004); it does not make the answer stable over time. Removal (BR-009) must turn a valid identifier into a 404, and a change to the stored record turns it invalid. A copy kept after the read can outlive either change, and nothing can reach into a recruiter's browser or a shared cache to take it back. With `no-store` every check recomputes the hash against current storage. Removal is not built, and what a removed certificate keeps is not decided; no cache invalidation exists either, and this header is what makes none necessary yet.
- **HTTP caching is not application caching.** `no-store` instructs HTTP caches between FastAPI and the reader: the browser, a proxy, a CDN in the hosting layer (D-04). It is not read by the BFF's public read cache: `getPublic` (`apps/web/src/server/utils/fastapi/cache.ts`) stores whatever it is given for its TTL and ignores response headers. Keeping verification answers out of Redis is therefore a rule, not a consequence of the header: no BFF procedure or page caches a verification answer, through `getPublic` or otherwise, until removal is designed and says how a cached answer is cleared (PRD, Step 5 tasks). FastAPI keeps no cache of its own for this route: each request is one database read.
- **Unresolved: the BFF's certificate caching policy.** The certificate summary is withdrawn from the public read cache candidates named above until that design exists. It must decide whether to cache at all; which answers (only `valid`, or `invalid` and 404 too); the TTL, which bounds how long a removed certificate can still answer `valid`; how removal deletes the entry; and the key, since a key built from the path, as `getPublic` builds it, holds the whole identifier, a bearer link that ADR 0004 keeps out of logs the application writes. The fail-open reasoning above (public, not critical data) does not carry over unchanged: a stale `valid` after removal is a wrong answer, not merely an old one.
- **Unchanged.** Only requests that reach this route opt in. Every other FastAPI route answers as before: `/health` sends no `Cache-Control`, and the auth routes keep their own `no-store`. Answers produced before the route is reached, such as a 405 for another method or a 404 for an unmatched path, carry no `Cache-Control` either; they describe no certificate. The BFF still sends `private, no-store` on every `/api/v1` proxy and `/api/trpc` answer, and the health check stays in the public read cache.

### Rejected in this amendment

- **A short `max-age` on valid answers.** Tempting: a QR Code scanned many times would cost fewer database reads. But no purge reaches a recruiter's browser, and the hosting layer is not chosen (D-04), so the staleness window after removal could not be bounded or cleared.
- **`no-store` on the 200 answers only.** Smaller, and an old 404 is less harmful than an old `valid`. But a cached 404, 503 or 500 can still describe storage or an outage that has changed, and one rule for every answer the route makes is easier to test.
- **`no-store` on every route.** One line in a middleware, but it changes answers of routes that never asked for it; the opt-in stays per request.

### Consequences of the amendment

- Every check, repeated scans of the same QR Code included, costs one database lookup and one SHA-256. The route has no rate limit yet (BR-010 sets none for it).
- It fails toward a fresh answer: no HTTP cache that honours the header serves an old result. A cache that overrides origin headers, as some CDN settings do, would break it quietly; check that when D-04 picks the hosting.
- Caching a verification answer in the BFF needs another amendment here, written with the removal design.
