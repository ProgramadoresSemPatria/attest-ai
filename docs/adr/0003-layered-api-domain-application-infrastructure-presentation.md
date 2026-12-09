---
status: accepted
date: 2026-12-07
type: software
---

# ADR 0003: Layered API: domain, application, infrastructure and presentation

## Context

The API mixes three things that change for different reasons: assessment rules (scores, Independence Score, when to issue a certificate), external providers (Gemini, Groq, DuckDB, a future sandbox, a database still open in D-04) and the HTTP contract. Providers here will change: a model swapped, a new sandbox for the step 6 tracks, a database chosen only in step 5.

The obvious option, one module per feature with route, service and model together, is shorter, but couples scoring rules to the AI SDK and the ORM, so swapping a provider means touching business rules.

## Decision

Organize `apps/api/src/` in four layers, with dependencies pointing inward only:

- `domain/`: entities, value objects, policies (scoring and issuing rules) and exceptions; imports no FastAPI, DuckDB or AI SDK.
- `application/`: use cases (generate challenge, submit, answer interview, certify), ports (interfaces for AI, execution, hashing, repositories) and DTOs.
- `infrastructure/`: port implementations (database, redis, ai, execution, cryptography, observability).
- `presentation/`: routes in `api/v1`, request and response schemas, middleware and FastAPI dependencies.

## Rejected alternatives

- **Feature modules (route, service and model per feature).** Fewer files and faster to start; rejected because the PoC will swap the AI provider, the executor and the database, and each swap would touch scoring rules.
- **Everything in `main.py`.** Works for the first route; becomes one file mixing prompts, SQL and rules before step 3.

## Consequences

- More files and more indirection: a simple route goes through schema, use case, port and implementation.
- Rule tests (BR-006, BR-007, BR-008) run without AI or a database, using fake port implementations.
- Possible quiet failure: an infrastructure import inside `domain/` breaks nothing at once, it only erodes the separation. An import check in the lint is worth adding once the layers have code.

## Amendment (2026-12-08: accepted, and the layers are checked on every change)

Accepted by the team. Two facts in the Context above are out of date: the database is PostgreSQL (ADR 0006), and the providers now known are Gemini or Groq by configuration (ADR 0001), DuckDB in a child process (ADR 0002) and, if its spike passes, LangGraph for the interview (D-09). Each one is an implementation in `infrastructure/` behind a port in `application/ports/`; none of them reaches `domain/` or `application/`.

- The "import check worth adding" in the Consequences is added: `lint-imports` (import-linter, a dev dependency) runs in the gate and in CI. Its contracts live in `apps/api/pyproject.toml`: `presentation` and `infrastructure` sit above `application`, which sits above `domain`, and neither of the top two imports the other; `domain` and `application` import no web framework, database driver, token or hashing library; `utils` imports no layer.
- `main.py` is the composition root and `config.py` is read by any layer, so neither belongs to a layer.
- A provider SDK added later (DuckDB, Gemini, Groq, LangGraph) joins the forbidden list in the same change that adds it.

### Rejected in this amendment

- **Review only, no automatic check.** No new dependency, but four people work in parallel until 2026-12-13, which is when shortcuts land; a wrong import would pass review and become the pattern.
- **A hand-written test that greps the imports.** No dependency, but it misses indirect imports and every new rule is more code to maintain.

### Consequences of the amendment

- One dev dependency more (import-linter, with grimp), locked by hash and covered by `pip-audit`.
- The quiet failure in the Consequences becomes loud: a wrong import fails the gate with the file and line.
- A new SDK left out of the forbidden list passes silently; the list is only as complete as the last change that kept it.
