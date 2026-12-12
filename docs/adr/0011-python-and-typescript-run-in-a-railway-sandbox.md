---
status: accepted
date: 2026-12-12
type: software
---

# ADR 0011: Python and TypeScript run in a Railway Sandbox per execution, isolated again inside it

## Context

The Full Stack track runs the candidate's TypeScript against Vitest files and the AI Engineer track runs Python against pytest files (BR-001, BR-004). This is arbitrary code from an anonymous candidate, so BR-003 asks for no secrets, no network, no access to the database and CPU, memory and time limits. ADR 0002's DuckDB child process cannot do that: it is SQL only, and a Python or Node process inside the API container sees the API's environment and network.

D-01 settled on Railway only. The product already deploys there, and regular Railway services cannot run a sandbox (no privileged containers and no Docker-in-Docker). Railway Sandboxes are separate Linux machines created over the API. But **every sandbox has outbound internet and no switch to turn it off**, and a project token controls everything in its environment.

`apps/api/scripts/railway_sandbox_check.py` ran on a real sandbox on 2026-12-12 and printed `ALL OK`. Template build took 38 s once, a sandbox started in 2.6 s and 2.7 s, the first Vitest run took 6.2 s and pytest 1.7 s. Inside the isolation the code reached no internet or DNS, ran as `nobody` with no capabilities, saw no Railway variable, and an endless loop was killed at the time limit.

## Decision

- **One sandbox per execution, destroyed afterwards.** `RailwaySandbox` (`apps/api/src/infrastructure/execution/railway_sandbox.py`) warms the template in the background when the API starts (`lifespan` in `main.py`), creates a sandbox per execution, opens a shell session, runs one command and destroys the sandbox. If a destroy fails, Railway's idle timeout of 5 minutes removes it.
- **A token of an empty environment.** `RAILWAY_SANDBOX_TOKEN` is a project token of the `sandbox` environment, which holds no service and no variable of the product. Production's token is never used.
- **Isolated again inside the sandbox.** `SandboxCodeExecutor` (`apps/api/src/infrastructure/execution/code_executor.py`) runs each test file on its own in `unshare --net --pid --mount --ipc`, with loopback only and a read-only disk except fresh `tmpfs` folders, as `nobody` with no capabilities and `no_new_privs`, under `prlimit`, an empty environment and `timeout -s KILL`.
- **Hidden tests never leave.** A hidden file is readable only during its own run. Only the output of failed visible files comes back (BR-002).
- **Passing needs proof.** A TypeScript file passes on Vitest's exit code. A Python file passes only when a driver exits with a code drawn for that run and sent on stdin, and only if at least one test passed and none failed or was skipped. So `os._exit(0)` or `pytest.skip()` in the candidate's module does not pass.
- **A cap per API instance.** At most 10 sandboxes at once, below Railway's 50 per environment. Above it, a run waits 5 s and then answers "try again" (`ExecutionBusy`), the same as the SQL executor.
- **One entry for callers.** `part_tests.py` (`apps/api/src/application/services/part_tests.py`) exposes `run_part_tests` for submissions, `run_visible_part_tests` for `POST /challenge/execute` (sending no hidden test to the sandbox, BR-019) and `verify_challenge` to check every generated part before it is shown (BR-002).
- **Tracks open by configuration.** Full Stack and AI Engineer start only with `CODE_TRACKS_OPEN=true` and a token set (`open_tracks` in `main.py`). Without both, the start is refused before any AI call (BR-001).

## Alternatives

- **E2B.** It has a no-internet switch and a Python SDK. Switch if Railway's sandbox stops starting in a few seconds, or if its isolation check fails. Switching costs a second vendor and its plan, plus a new `SandboxHost`; the executor and its isolation script stay.

## Rejected alternatives

- **Run Python and Node in the API container, like ADR 0002's child process.** It costs no vendor and adds no latency, but the process shares the API's network and kernel, and reaching secrets through `/proc` or the network is one bug away.
- **Run the tests in the browser (Pyodide, WebContainers).** It is free and instant, but the browser can forge the result, which BR-004 forbids for the evidence. It may come back for visible tests only.
- **Trust Railway's sandbox without extra isolation.** It is simpler and saves the `unshare` script, but the candidate's code would then reach the internet: it could pull answers or call an AI, which goes against BR-003 and BR-005.

## Consequences

- **Each execution costs a sandbox start** (about 3 s) plus the test files, each in its own run. A part with 5 files takes about 10 to 20 s. Background warm-up on startup builds or confirms the template ahead of the first candidate (38 s when the template changed).
- **The candidate's code runs in the same process as the tests**, so code that inspects the interpreter can still find the drawn exit code. This is mitigated, not prevented, and the interview (BR-006) is the second check.
- **Fails closed.** If Railway is down, a part's run answers "try again" and decides nothing about the code. A code that does not fit in one command (about 100 KB) fails its tests with "the code is too large".
- **Changing `TEMPLATE` makes the next execution wait for a new build.** Run `apps/api/scripts/railway_sandbox_check.py` before the deploy that changes it.
- **Billed per sandbox-second on Railway.** The cap and the idle timeout bound the bill, not the number of candidates.
