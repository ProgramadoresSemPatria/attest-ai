---
status: accepted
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

## Amendment (2026-12-08: a child process per execution, with resource limits)

Accepted by the team, with this change. DuckDB's locks are not an operating-system boundary: inside the API process, a crash in DuckDB or a query that exhausts memory takes the API down for every candidate, and the process environment holds the API's secrets. Each execution now runs in two layers:

- **DuckDB locks:** the ones in the Decision above, plus a memory limit, a single thread, no spilling to disk and a cap on the rows returned. Set before the candidate's SQL runs, then locked.
- **A child process per execution:** the API starts a fresh process for each run and passes it only the challenge dataset and the candidate's SQL; it returns the result rows or an error and exits. It starts with an environment that has no secrets (no database or Redis URL, no AI keys, no `SECRET_KEY`), runs under operating-system memory and CPU limits, and is killed when it passes the time limit.
- **No database access:** the child never connects to PostgreSQL or Redis. The API reads the challenge from PostgreSQL before the run and writes the result after it, linked to the assessment.
- **Concurrent runs:** each API instance runs at most a configured number of executions at once; above it the request is refused with a retryable error, never queued without bound.
- **Fail closed:** a killed or limited run counts as a failed execution ("time limit exceeded" or "resource limit exceeded") and toward the per-assessment limit (BR-010); it never counts as passing.
- The BR-003 test grows to: read a file, reach a URL, read an environment variable, install or load an extension, an exploding `CROSS JOIN` and an endless recursive query. Each is refused or killed, and the API still answers afterwards.

### Rejected in this amendment

- **Keep DuckDB in the API process (the original decision).** No process start-up per run, but a DuckDB crash or a memory blow-up stops the API for everyone, and the secrets sit in the same process.
- **A separate sandbox container now (D-01).** Real operating-system isolation, but a new service and tool to learn inside the 2026-12-13 deadline. It stays the path if this becomes a product.
- **A thread with DuckDB's interrupt only.** Lighter than a process, but it shares the API's memory and secrets, and a hang inside DuckDB's native code may not stop on interrupt.

### Consequences of the amendment

- Each execution pays for a process start and a dataset load (tens to hundreds of milliseconds; to be measured). The concurrency cap turns heavy load into "try again" answers instead of an API out of memory.
- The operating-system limits are Linux features: on a Windows dev machine only the time-limit kill applies, so the resource cases of the BR-003 test prove something only on Linux (CI or Docker).
- Still not an operating-system sandbox. SQL alone, under the locks, can no longer reach the secrets or take the API down. A DuckDB bug that lets the SQL run native code, though, can do whatever the container's user can, including reading the API process's environment through `/proc`, unless the child runs as a separate unprivileged user. Rare and loud only if someone watches; the D-01 sandbox closes it.
