# Architecture Decision Records

An ADR records one decision that a reader of the code would otherwise question or undo: what was observed, what was chosen, what was turned down and what it costs. Requirements live in [docs/PRD.md](../PRD.md); rules for working on the code live in [AGENTS.md](../../AGENTS.md).

## When to write one

Only when all three hold:

1. **Contested or surprising.** A reasonable person would try the other thing.
2. **Expensive or quiet to get wrong.** Undoing it costs a migration, a rewrite, money or user data, or the mistake would go unnoticed.
3. **Settled.** If it is still being argued, it is an open decision in the PRD, not an ADR.

A conventional choice with no real rejected alternative is a rule and goes in AGENTS.md. A product behaviour is a requirement in the PRD. Most features need no ADR; the ones that touch an existing decision amend it.

## Shape

Sections, in this order, followed only by amendments:

- **Context:** what was observed, with evidence a reader can check, and why the obvious option fails here.
- **Decision:** in the imperative, naming the file or setting that carries it.
- **Alternatives** (optional): options that stay viable, each with the concrete trigger that would make us switch and what switching costs.
- **Rejected alternatives:** at least one; why it was tempting, then what rules it out.
- **Consequences:** what it costs, what it makes harder, and how it fails (loudly or quietly; grants access or denies it; loses data or keeps it).

Create one with `project_docs.py adr <project> --title "<decision>"`; it takes the next number and adds a row to the index below. Or copy [TEMPLATE.md](TEMPLATE.md), which is the shape above with a hint in each section; [ADR 0004](0004-certificate-id-is-a-salted-sha-256-hash.md) is a short finished example. `node scripts/verify-docs.ts` (a CI job) fails when an ADR breaks the shape: sections out of order, no rejected alternative, a section other than `## Amendment (...)` after Consequences, an H1 that is not `# ADR NNNN: ...`, a status other than `proposed`, `accepted` or `superseded`, or a row missing from the index.

## Amendments, not new ADRs

When a decision is revisited, append `## Amendment (<what prompted it>)` at the end of the same ADR. If the original claim turned out wrong, the amendment says so. The original sections are not edited, so a reader sees what was believed and why it changed. Numbers are never reused.

## Index

| ADR | Decision |
| --- | --- |
| [0001](0001-dual-ai-gemini-generates-and-grades-groq-interviews.md) | Dual-AI: Gemini generates and grades, Groq runs the interview with Gemini as fallback (amended: Gemini, Groq or both, by configuration) |
| [0002](0002-candidate-sql-runs-in-in-memory-duckdb.md) | Candidate SQL runs in an in-memory DuckDB, one database per execution, with no external access (amended: in a child process with resource limits and no secrets) |
| [0003](0003-layered-api-domain-application-infrastructure-presentation.md) | Layered API: domain, application, infrastructure and presentation (amended: accepted, checked by import-linter) |
| [0004](0004-certificate-id-is-a-salted-sha-256-hash.md) | The certificate is identified by a salted SHA-256 hash of its record (amended: salt per certificate; signature or blockchain after the MVP, D-10; canonical record v1; scores stay in v1 record and hash, omitted from public and issue responses; the language is only how it is shown) |
| [0005](0005-the-browser-talks-to-trpc-in-next-and-only-next.md) | The browser talks to tRPC in Next, and only Next calls FastAPI (amended: adopted with login, proxy and Redis cache; certificate verification answers `no-store`, kept out of the BFF cache until removal is designed) |
| [0006](0006-accounts-in-postgresql-sessions-and-codes-in-redis.md) | Accounts in PostgreSQL, sessions and codes in Redis (amended: JWT access token, refresh token in Redis) |
| [0007](0007-google-and-github-login-link-to-the-account-by-verified-e-mail.md) | Google and GitHub login link to the account by verified e-mail, stored as two columns |
| [0010](0010-a-table-is-declared-only-in-the-change-whose-code-uses-it.md) | A table is declared only in the change whose code uses it |
| [0011](0011-python-and-typescript-run-in-a-railway-sandbox.md) | Python and TypeScript run in a Railway Sandbox per execution, isolated again inside it |
