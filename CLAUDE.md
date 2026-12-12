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
- Migrations, after a model or migration changes → `alembic check` and `ATTEST_TEST_POSTGRES_URL=... pytest -q tests/test_migrations.py` ("Migrations" in AGENTS.md)
- Known vulnerabilities → `pip-audit -r requirements.txt --require-hashes --disable-pip`
- After editing dependencies in `pyproject.toml` → regenerate both `requirements*.txt` with the `uv pip compile`
  lines in AGENTS.md, then reinstall and rerun the gate.

Web, from `apps/web`:

- Lint → `pnpm lint`
- Types → `pnpm typecheck` (`next typegen` + `tsc --noEmit`)
- React Doctor → `pnpm run react-doctor` (not `pnpm doctor`, which is pnpm's own command)
- Build → `pnpm build`
- All four at once → `pnpm check`. Run it after any change in `apps/web` and report its output.
- Tests → `pnpm test` (not part of `check`; run it too).
- After adding a package → `pnpm audit --prod`.
- When an API route or schema the web consumes changed → run both gates.

Docs, from the repo root:

- After any change to a `.md`, a BR, D-NN or ADR id, or a file path a doc cites → `node scripts/verify-docs.ts`.

A green gate does not cover: the assessment BRs (only BR-003, BR-011 to BR-014, BR-016 and BR-017 have tests, BR-002 only for the answer key and the Blueprint drawing and fallback, BR-004 only its comparison and BR-007 only its score formula; the ADR 0004 certificate hash core, its storage and its verification use case are tested on their own, but BR-006, BR-008 and BR-009 are not covered), PostgreSQL and real Redis (tests use SQLite and fakeredis; only the migration tests and the certificate repository, verification and verification route tests can also run on PostgreSQL, with `ATTEST_TEST_POSTGRES_URL`, each in a database of its own), the e-mail provider (Resend, D-07, never called for real), Google and GitHub login (BR-016: faked in tests, never called for real), the real Gemini and Groq models, the memory and CPU
limits of the SQL child process (Linux only, and no test goes past them), the Dockerfiles (never built) and the deploy. Say which of these your change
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
