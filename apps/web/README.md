# attest.ai web

Next.js 16 app and BFF for attest.ai. The browser talks only to this app; only its server calls FastAPI (ADR 0005). Rules for agents are in [AGENTS.md](../../AGENTS.md) and [apps/web/AGENTS.md](AGENTS.md).

## Run

```bash
pnpm install --frozen-lockfile
cp .env.example .env   # then fill API_URL, PUBLIC_ORIGIN, and REDIS_URL for the cache
pnpm dev               # http://localhost:3000, FastAPI must be running on API_URL
pnpm check             # lint + typecheck + React Doctor + build
pnpm test              # node --test over tests/
pnpm test:ui           # Vitest over tests/ui/: components and hooks in jsdom
```

The browser journeys in `tests/journeys/` (Playwright) need the API, PostgreSQL and Redis, so pytest starts them: see the commands in [AGENTS.md](../../AGENTS.md).

## How it reaches FastAPI

- `/api/trpc`: typed procedures (`src/server/api/routers/`, one per file), used from components through `useTRPC` and the hooks in `src/hooks/`.
- `/api/v1/*`: same-origin proxy to FastAPI's `/api/v1/*`, for what tRPC does not cover.
- Both forward only allowlisted headers, pass the session cookies through and answer `Cache-Control: private, no-store`. FastAPI owns login, sessions and every auth rule.
- Certificate links and QR Codes (`src/components/certificate/`) are built from `PUBLIC_ORIGIN`, a server-only variable, never from request headers. Render them only in a dynamically rendered page: a prerendered one keeps the origin from build time.
- Public reads (health, later the certificate summary) are cached in Redis under `web:` keys; without `REDIS_URL` they go straight to FastAPI.
