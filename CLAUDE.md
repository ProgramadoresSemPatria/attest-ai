# CLAUDE.md

Instructions for Claude Code in this repo. The contract shared by every agent is [AGENTS.md](AGENTS.md),
imported below; this file adds only what is specific to Claude Code.

## Before you claim done

Treat this as the pre-merge gate. Run each line your change touches and report its output; name any line you
skipped.

API, from `apps/api` with the virtualenv active:

- Lint → `ruff check .`
- Formatting → `ruff format --check .` (`ruff format .` fixes it)
- Types (mypy strict) → `mypy src`
- Layers (ADR 0003) → `lint-imports`
- Tests → `pytest -q`
- Migrations, after a model or migration changes → `alembic check` and `ATTEST_TEST_POSTGRES_URL=... pytest -q tests/test_migrations.py tests/test_certificate_issue_migrated.py` ("Migrations" in AGENTS.md)
- Known vulnerabilities → `pip-audit -r requirements.txt --require-hashes --disable-pip`
- After editing dependencies in `pyproject.toml` → regenerate both `requirements*.txt` with the `uv pip compile`
  lines in AGENTS.md, then reinstall and rerun the gate.

Web, from `apps/web`:

- Lint → `pnpm lint`
- Types → `pnpm typecheck` (`next typegen` + `tsc --noEmit`)
- React Doctor → `pnpm run react-doctor` (not `pnpm doctor`, which is pnpm's own command)
- Build → `pnpm build`
- All four at once → `pnpm check`. Run it after any change in `apps/web` and report its output.
- Tests → `pnpm test` and `pnpm test:ui` (not part of `check`; run both too).
- After adding a package → `pnpm audit --prod`.
- When an API route or schema the web consumes changed → run both gates.

Docs, from the repo root:

- After any change to a `.md`, a BR, D-NN or ADR id, or a file path a doc cites → `node scripts/verify-docs.ts`.

A green gate does not cover: the assessment BRs beyond their tests (BR-002 to BR-007, BR-010, BR-014, BR-015, BR-017 and BR-018 are tested through the API on SQLite: a blank or starter-code part, no part answered, a late submission, both AIs down with prepared questions and a pending grade retried, passed and not passed; BR-008 through issue from a passed assessment; BR-009 through the verification route and page), PostgreSQL and real Redis (tests use SQLite and fakeredis; only the migration, certificate repository, verification, verification route, issue and candidate name tests can also run on PostgreSQL, with `ATTEST_TEST_POSTGRES_URL`, each in a database of its own; the web's verification service and results procedures run against the real API only with `ATTEST_TEST_BFF=1` (the results ones with scripted AI and `ATTEST_TEST_REDIS_URL`), and the verification page from Chrome to PostgreSQL only with `ATTEST_TEST_E2E=1`, and the candidate name form and the Playwright journeys (sign-up, password reset, an assessment to its certificate, the dashboard) from Chrome to PostgreSQL and Redis only with `ATTEST_TEST_E2E=1` and `ATTEST_TEST_REDIS_URL`), the e-mail provider (Resend, D-07, never called for real), Google and GitHub login (BR-016: faked in tests, never called for real), the real Gemini and Groq models, the Railway sandbox for code parts (faked in tests; the AI Engineer and Full Stack Blueprints ran only on the test machine),
the memory and CPU limits of DuckDB execution (no test goes past them), the Dockerfiles (built and run locally once, not in CI) and the deploy. Say which of these your change
touches instead of reporting it as verified.

## Commands you will use

The full table is "Commands" in AGENTS.md. The ones you need most:

- `fastapi run src/main.py` (`apps/api`): the API on port 8000; `fastapi dev src/main.py` adds reload. Docs
  at `/docs` only when `ENVIRONMENT=dev` (default is `prod`, which hides them).
- `pnpm dev` (`apps/web`): the web on port 3000.
- `pytest -q` and `pnpm check`: the fastest checks on each side.

@AGENTS.md

## Done when

- Everything in "Done when" in AGENTS.md holds.
- The PRD Tasks section reflects what this change finished.
