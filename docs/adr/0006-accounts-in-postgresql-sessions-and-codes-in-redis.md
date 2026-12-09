---
status: accepted
date: 2026-12-08
type: software
---

# ADR 0006: Accounts in PostgreSQL, sessions and codes in Redis

## Context

The candidate now has an account, and the certificate is kept in it (BR-011 to BR-013). That needs a durable store for accounts and, later, assessments and certificates, plus a store for short-lived security state: login sessions, e-mail codes and attempt counters, each with its own expiry.

The obvious login for an API is a JWT access token plus a refresh token. It fails BR-012 here: a JWT stays valid until it expires, so logout and "end every session after a password reset" need a denylist in a store anyway, and the PoC would carry both the token logic and the store. DuckDB, already in the stack for candidate SQL (ADR 0002), allows one writing process and would put account data next to the engine that runs untrusted SQL.

## Decision

- Accounts live in PostgreSQL (`accounts` table, model in `apps/api/src/infrastructure/database/models.py`; no migration generated yet), reached through SQLAlchemy async with asyncpg. The schema changes only through Alembic migrations.
- The session is an opaque random token (32 bytes) in an HttpOnly, SameSite=Lax cookie (`__Host-attest_session` in prod). Redis keeps only its SHA-256, with a 7-day expiry, plus a per-account index so a password reset ends every session. Superseded by the amendment below.
- E-mail codes are stored in Redis as an HMAC keyed by `SECRET_KEY`, single-use (`GETDEL`), with an attempt counter. Rate limits are Redis counters.
- Every Redis error refuses the request with 503 (fail closed). Login and every logged-in route depend on Redis.
- Settings: `DATABASE_URL`, `REDIS_URL`, `SECRET_KEY`, `FRONTEND_ORIGINS` (`apps/api/src/config.py`); the API refuses to boot in prod without them.

## Alternatives

- **SQLite file for accounts.** One less service, and the tests already run on SQLite. Switch if hosting offers no managed PostgreSQL; switching costs a persistent volume and a single API process.

## Rejected alternatives

- **JWT access + refresh tokens.** Tempting because it is the usual API login and needs no lookup per request. Ruled out because logout and the post-reset sign-out still need a server-side denylist, and a stolen token keeps working until it expires; an opaque session in Redis does the same job with one mechanism.
- **Login in Next (BFF with tRPC, ADR 0005).** Ruled out because the certificate and its owner live in FastAPI: splitting the session from the data would put the ownership check on two servers.
- **Redis optional, login degraded when it is down.** Keeps logging in possible during an outage, but leaves codes and passwords without attempt limits. The PoC prefers being down to being open.

## Consequences

- Two more services to run and pay for (PostgreSQL and Redis); D-04 must host both.
- A Redis outage logs everyone out of the app until it returns (loud: every logged-in route answers 503). A Redis flush ends every session; nothing else is lost.
- Each logged-in request costs one Redis read; account data costs a PostgreSQL read.
- Tests run on SQLite and fakeredis: PostgreSQL-only behaviour (case, constraint names) is covered only by `alembic upgrade head` on a real PostgreSQL, not by the test suite.

## Amendment (2026-12-08: JWT access token plus rotating refresh token)

The web is a BFF in front of this API, so the JWT pattern rejected above comes back, sized so that a Redis outage does not log everyone out.

- **Access token:** HS256 JWT, 60 minutes, in an HttpOnly, SameSite=Lax cookie (`__Host-attest_access` in prod). Claims: account id (`sub`), session start (`sid`, microseconds), `typ`, `iat`, `exp`; no personal data. Signed with a key derived from `SECRET_KEY`, so it never shares a key with the e-mail codes. Checked on every request against the account row in PostgreSQL, never against Redis (`apps/api/src/infrastructure/cryptography/access_tokens.py`).
- **Refresh token:** opaque, 32 random bytes, 7 days, cookie scoped to `/api`, so the web BFF's `/api/trpc` and `/api/v1` proxy receive it and pages never do (`__Secure-attest_refresh` in prod; ADR 0005). Redis keeps only its SHA-256. Each refresh consumes it with `GETDEL` and issues a new one in the same family; presenting a spent token ends the whole family (`apps/api/src/infrastructure/redis/refresh_token_store.py`).
- **Ending sessions after a password reset:** the account gets a nullable `password_changed_at` column. A reset sets it; an access or refresh token whose session started before it is refused. The session start is carried unchanged through refreshes, so a stolen refresh token cannot renew past a reset. One column and one comparison on a row that is read anyway; no per-account index in Redis.
- **Redis down:** an open session keeps working until its access token expires (up to 60 minutes); login, sign-up, refresh, logout and code routes answer 503.
- **Layout:** Redis code lives in `apps/api/src/infrastructure/redis/` (client and fail-closed rule, keys, one module per store); PostgreSQL in `apps/api/src/infrastructure/database/` (engine with pool and timeouts, models, repository).

### Rejected in this amendment

- **A `token_version` counter on the account.** Same effect as `password_changed_at`, but a number with no meaning of its own; the timestamp also answers "when was the password last changed".
- **No marker at all, accepting that access tokens live up to 60 minutes after a reset.** Simpler on paper, but a refresh token would then keep renewing for up to 7 days unless Redis also indexed every login per account, and BR-013 requires the reset to end the attacker's session.
- **Access token revoked on logout through a Redis denylist.** Would put Redis back on every request and lose the outage tolerance; the 60-minute lifetime bounds the exposure instead.

### Consequences of the amendment

- A Redis outage no longer logs everyone out; a logout leaves the access token valid until it expires (up to 60 minutes).
- Each logged-in request costs one PostgreSQL read and no Redis read.
- The Consequences above about Redis outages and per-request Redis reads no longer hold.
