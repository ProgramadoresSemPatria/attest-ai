---
status: proposed
date: 2026-12-07
type: software
---

# ADR 0005: The browser talks to tRPC in Next, and only Next calls FastAPI

## Context

The web needs typed calls to the API, and some calls will carry data the browser must not shape on its own (BR-004: results and scores come from the server). The obvious option, the browser calling FastAPI directly, needs CORS on the API, exposes the API URL and leaves the front end without end-to-end types.

## Decision

- The browser calls only tRPC procedures at `/api/trpc` (`apps/web/src/app/api/trpc/[trpc]/route.ts`), through TanStack Query (`apps/web/src/services/trpc/client.tsx`).
- Procedures live in `apps/web/src/services/trpc/routers/` and call FastAPI through `apps/web/src/services/api.ts`, which is server-only, reads `API_URL` from the environment and sets a timeout.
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
