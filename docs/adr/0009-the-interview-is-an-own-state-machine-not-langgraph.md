---
status: proposed
date: 2026-12-09
type: software
---

# ADR 0009: The interview is our own state machine in the application layer, not a LangGraph graph

## Context

D-09 in `docs/PRD.md` asks how the turns of the BR-006 interview are driven. It chose LangGraph with a PostgreSQL checkpointer if a half-day spike passed, and our own state machine otherwise. Since then the interview rules were settled, and they leave little for a graph engine to do:

- Nothing is graded during the interview; grading runs after it ends (BR-006, BR-007).
- Each next question is written in the background while the candidate answers the current one, so a deeper question comes two questions after the answer it is about (BR-006).
- A question is shown only after a deterministic server check; a failed output is retried with the reason, then with a clean context without the candidate's answers, then the interview ends or falls back to a prepared question (BR-006, ADR 0001).
- 2 to 3 questions spread over the parts, plus at most 1 deeper one, at most 4 (BR-006).

These are our rules, and each needs a test that names a BR. The obvious option, LangGraph, would hold the state and the pauses, but the rules above would still be our code inside its nodes, and the D-09 notes list open bugs in exactly the features this flow needs (interrupts, retries, checkpoints). The MVP is due 2026-12-13 and nobody on the team has used it.

## Decision

Drive the interview with plain Python:

- The rules are pure functions in `apps/api/src/domain/policies/interview_flow.py` (caps, part spread, deeper question, answers) and `apps/api/src/domain/policies/question_check.py` (the question check), over the entities in `apps/api/src/domain/entities/interview.py`.
- The application layer runs the turns behind ports (ADR 0003): a question source port with an AI and a prepared-question implementation, chained, and an interview repository. The state of an interview is a row per interview and per turn in PostgreSQL, so any API instance can resume it after a restart.
- No new dependency.

## Rejected alternatives

- **LangGraph with a PostgreSQL checkpointer (D-09 option 1).** Tempting: pause and resume, a snapshot per step and a graph that reads well in the pitch. Ruled out because the flow is now linear with a fixed cap, the hard parts (the question check, the fallback order, the lag of the deeper question) are ours either way, its checkpointer brings its own tables, driver and pool beside Alembic, and the bugs listed in D-09 sit in the features we would lean on, with no time left to work around them.
- **No orchestration (D-09 option 4).** A fixed list of questions asked in order. Ruled out: no deeper question and no resume, which BR-006 needs.

## Consequences

- We write and test resume, the caps and the duplicate answer ourselves; a missed case fails quietly as a wrong turn, so each rule has a test that names BR-006.
- Switching to a graph engine later means moving the application-layer loop into its nodes; the domain rules stay as they are.
- Nothing about a pause is held in memory: a restart or a second instance loses only a question being written, which the next request writes again.
