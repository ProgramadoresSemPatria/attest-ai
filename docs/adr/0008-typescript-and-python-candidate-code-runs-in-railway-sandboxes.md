---
status: proposed
date: 2026-12-09
type: software
---

# ADR 0008: TypeScript and Python candidate code runs in Railway Sandboxes, one per execution

## Context

The Full Stack track (BR-018) runs TypeScript, with React tests in a simulated DOM, and the AI Engineer track will run Python. BR-003 requires that code to run isolated from the server, with no internet, no secrets, no database access, CPU, memory and time limits, and destroyed after each execution. DuckDB in a child process (ADR 0002) covers SQL only.

D-01 and D-04 in docs/PRD.md list the options with their sources. The obvious one, a container on the same host as the API, shares the host kernel and is not enough for untrusted code; regular Railway services also cannot run privileged containers, Docker-in-Docker or Judge0. The team of 4 knows Railway and has not used Cloudflare Workers or Kubernetes, and the MVP is due 2026-12-13.

## Decision

- Host everything on Railway (D-04 option A): web, API, PostgreSQL, Redis and the sandboxes.
- Run each TypeScript or Python execution in its own Railway Sandbox, created through Railway's HTTP API from the API's code execution port (ADR 0003), and destroyed in a `finally` with a short idle timeout as a second guard.
- Build the sandbox from a template with Node, TypeScript, Vitest, happy-dom, Testing Library and React preinstalled (Python, pytest and Pydantic for AI Engineer later), so an execution never downloads packages.
- Inside the sandbox, block outbound traffic before running the candidate's code, then run it as an unprivileged user; copy the hidden tests in only to grade (BR-003).
- Keep the Railway token in the API's configuration only, never inside the sandbox. Cap concurrent sandboxes with a counter in Redis.
- Stay `proposed` until the step 6 spike in docs/PRD.md passes: create, run and destroy a sandbox and time it, and from inside fail to reach the internet and the private network.

## Alternatives

- **One VM with Docker and gVisor** (D-04 option D variant). Real isolation without a cluster. Switch if the spike shows that egress cannot be blocked inside a Railway Sandbox; switching means a VM to run and patch, behind the same port.

## Rejected alternatives

- **Cloudflare Sandbox SDK** (options B and C). Tempting: generally available, cheap per second. Ruled out by a second vendor and a TypeScript Worker nobody on the team has run, and, for option C, rewriting the Redis stores of ADR 0006.
- **Kubernetes Jobs with gVisor or Kata** (option D). Tempting: strongest at scale, egress blocked by a NetworkPolicy. Ruled out by a cluster to learn and pay for before 2026-12-13.
- **Running the tests in the browser.** Tempting: free and instant. Ruled out because the browser's result can be forged (BR-004); it may only run visible tests for faster feedback.

## Consequences

- One vendor for everything: a Railway outage on pitch day stops the demo (record a video of the flow as a backup).
- Railway documents no egress filter in its default isolation mode, so blocking the internet is ours to do and to test; if it is wrong, it fails quietly and open (candidate code reaches the internet). The BR-003 test that tries to reach a URL is the check, run against a real sandbox.
- Start-up time is not documented: a slow start makes every execution slow. Measured in the spike.
- Output through the HTTP API is capped per stream, so test results are read from a compact reporter output, not the raw log.
- A sandbox that is never destroyed keeps billing; the `finally`, the idle timeout and the concurrency cap bound it.
