# attest.ai web

Next.js 16 app and BFF for attest.ai. The browser talks only to this app; only its server calls FastAPI (ADR 0005). Rules for agents are in [AGENTS.md](../../AGENTS.md) and [apps/web/AGENTS.md](AGENTS.md).

## Run

```bash
pnpm install --frozen-lockfile
cp .env.example .env   # then fill API_URL, and REDIS_URL for the cache
pnpm dev               # http://localhost:3000, FastAPI must be running on API_URL
pnpm check             # lint + typecheck + build
```

## How it reaches FastAPI

- `/api/trpc`: typed procedures (`src/services/trpc/routers/`), used from components through `useTRPC` and the hooks in `src/features/*/hooks.ts`.
- `/api/v1/*`: same-origin proxy to FastAPI's `/api/v1/*`, for what tRPC does not cover.
- Both forward only allowlisted headers, pass the session cookies through and answer `Cache-Control: private, no-store`. FastAPI owns login, sessions and every auth rule.
- Public reads (health, later the certificate summary) are cached in Redis under `web:` keys; without `REDIS_URL` they go straight to FastAPI.
