---
status: proposed
date: 2026-12-07
type: software
---

# ADR 0002: Candidate SQL runs in an in-memory DuckDB, one database per execution, with no external access

## Context

In the Data Engineer track the candidate writes free-form SQL that the server runs to check the tests (BR-003, BR-004). The candidate is anonymous: any SQL can arrive, including attempts to read server files, reach URLs, install extensions or hang the machine.

The obvious option, running it in the database that stores assessments and certificates, exposes other candidates' data and allows certificates to be altered.

## Decision

- Each execution creates an in-memory DuckDB database, loads only that challenge's dataset, runs the candidate's SQL and discards the database.
- Before running the candidate's SQL, the connection disables external access (`enable_external_access = false`), disables extension auto-install and auto-load, and locks the configuration (`lock_configuration = true`) so the SQL itself cannot turn anything back on.
- Execution has a time limit; when it is exceeded the connection is interrupted and the candidate sees "time limit exceeded".
- Lives in `apps/api/src/infrastructure/execution/`, behind a port.

## Rejected alternatives

- **SQLite.** Also in-memory and bundled with Python, but has fewer analytical functions (limiting Data Engineer challenges), and file access and extensions have to be blocked by other means.
- **Shared database (PostgreSQL) with a restricted user.** Closer to real production, but one wrong grant exposes other candidates' data, and one heavy query slows everyone.

## Consequences

- A large challenge weighs on the API process memory; the generated dataset size needs a limit.
- DuckDB runs inside the API process: a bug in DuckDB itself that escapes the locks reaches the server. Acceptable for the PoC; if this becomes a product, execution moves to the D-01 sandbox.
- Possible quiet failure: if a new DuckDB version renames a setting, a lock may stop applying without an error. That is why BR-003 requires a test that tries to read a file and reach a URL; that test going red is the alarm.
