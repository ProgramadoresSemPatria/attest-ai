---
status: proposed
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
