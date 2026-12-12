# Assessment API contract for the web and the BFF

What FastAPI serves for an assessment, from its start to its certificate, and what the BFF must do with each
answer. Behaviour comes from the requirements in [PRD.md](PRD.md). This page states only the wire contract
and how each route behaves at its edges. The route code is in `apps/api/src/presentation/api/v1/` and the
schemas are in `apps/api/src/presentation/schemas/`. If this page and the code disagree, the code is right;
fix this page in the same change.

## Rules for every route below

- Only the web server calls these routes (ADR 0005). It forwards the session cookie and does the
  refresh-and-retry it already does for the name and issue procedures. Every route needs login (401
  `UNAUTHENTICATED`). Every POST passes the origin check (403 `FORBIDDEN_ORIGIN`).
- Every answer, errors included, is sent `Cache-Control: no-store`. Never cache one, in Redis or anywhere else.
- JSON fields are camelCase. Request bodies reject unknown fields with 422 `VALIDATION_ERROR`. The exception
  is `POST /challenge/submit`, which ignores them (BR-004).
- Every error uses the shared body: `{"error": {"code", "message", ...}}`. Some refusals add a field, listed
  below. Each code has its pt-BR message in `apps/web/src/constants/errorCodes.ts`.
- Ownership: an assessment that belongs to another account, or that does not exist, answers the same 404
  `NOT_FOUND`. The BFF must not tell the two apart.
- Each route that calls the AI does its AI work inside an 8 s deadline (`route_ai_operation`). The BFF's
  timeout toward FastAPI is 10 s. When no provider gives a valid answer in time, the route answers 503
  `SERVICE_UNAVAILABLE`. What was already done stays stored, and **the same request resumes it**. Treat
  503 as "retry the same call", never as a refusal.
- A 409 `ASSESSMENT_STEP_CONFLICT` with `reason: "step_running"` means another request for the same
  assessment holds the step lease: it is running the solution or waiting on the AI. Retry the same call after
  a short wait (1 to 2 s). The retry returns what that request stored. The lease expires on its own after 30
  s.

## Shapes

```text
AssessmentOut {
  assessmentId: uuid, track: "data_engineer" | "ai_engineer" | "full_stack_engineer",
  status: "in_progress" | "passed" | "not_passed" | "abandoned",
  createdAt: datetime, endedAt: datetime | null,
  challenge: ChallengeOut,
  submission: SubmissionOut | null,
  turns: TurnOut[],                 // in order, the open question last with answer null
  interviewFinished: boolean,
  report: ReportOut | null,
  feedback: FeedbackOut | null
}
ChallengeOut { seed: int, scenario: string, parts: PartOut[] }   // Data Engineer: 2 parts
PartOut = SqlPartOut | TypeScriptPartOut                         // discriminated by "kind"
SqlPartOut { kind: "sql", statement: string, starterCode: string, tables: TableOut[] }
TableOut { name: string, columns: { name: string, sqlType: string }[], rows: (string | null)[][] }
  // cells are text in the column type's literal form (DATE "2026-01-31"); null is SQL NULL
TypeScriptPartOut { kind: "typescript", statement, starterCode, files: File[], visibleTests: File[] }
  // never served yet: Full Stack is off until the D-01 sandbox
SubmissionOut {
  testsPassed: int, testsTotal: int,  // every part together; a count, not a score
  executions: int,                    // executions this assessment spent (BR-010: at most 30)
  parts: { part: int, testsPassed: int, testsTotal: int,
           stopped: Failure | null,   // the whole run was stopped: no test passed
           result: QueryResultOut | null }[],
  submittedAt: datetime
}
QueryResultOut {                      // the candidate's own query on the part's visible tables
  outcome: "rows" | "failed",
  columns: string[], rows: (string | number | boolean | null)[][],  // at most 50 rows shown
  truncated: boolean,
  failure: Failure | null,
  message: string | null              // only for "sql_error": DuckDB's message about the candidate's query
}
Failure = "sql_error" | "forbidden" | "resource_limit" | "time_limit" | "invalid_dataset"
TurnOut { turn: 1 | 2 | 3, question: string, citation: CitationOut, answer: string | null }
CitationOut {
  part: int | null,                   // the part the cited lines are in; null if they span two parts
  lineStart: int | null, lineEnd: int | null,  // 1-based, inclusive, inside that part's own query
  documentLineStart: int, documentLineEnd: int, // the same lines in the whole submission
  snippet: string                     // text that appears on those lines
}
ReportOut { technicalScore: int, reasoningScore: int, independenceScore: int }  // 0 to 100 each
FeedbackOut {
  strengths: { text, evidence }[], mistakes: { text, evidence }[],
  improvements: { text, evidence }[], recommendations: string[]
}
InterviewStepOut { assessment: AssessmentOut, question: TurnOut | null, interviewFinished: boolean }
```

To highlight a citation, use `part` with `lineStart` and `lineEnd` in that part's editor. The AI reads the
whole submission as one text: each part's query comes after a line `-- Part N`, in order. The `document*`
fields count lines in that text.

No response carries the expected solutions, the hidden datasets, the prepared questions or a hidden test's
rows (BR-002). There is no pass mark, final score or weight anywhere (D-03).

## Routes

| Route | Body | Success | Refusals specific to it |
|---|---|---|---|
| `POST /api/v1/challenge/generate` | `{track}` | 201 `AssessmentOut` | 422 `CHALLENGE_TRACK_UNAVAILABLE` (any track but `data_engineer`); 409 `ASSESSMENT_IN_PROGRESS` + `assessmentId`; 409 `TRACK_WAITING_PERIOD` + `opensAt`; 429 `TOO_MANY_ATTEMPTS` (20 per IP per hour); 503 (also when the generated challenge failed its answer-key check: nothing is stored, so start again) |
| `GET /api/v1/assessment/{assessmentId}` | none | 200 `AssessmentOut` | 404 |
| `POST /api/v1/challenge/submit` | `{assessmentId, solutions: string[], telemetry?}` | 200 `InterviewStepOut` (first question) | 422 `VALIDATION_ERROR` (not one solution per part, a blank one, or over 20 000 characters); 409 `already_submitted` (different solutions after one was stored); 409 `step_running`; 409 `finished`; 429 `TOO_MANY_ATTEMPTS` (30 executions); 503 (no question yet, or every execution slot taken: same call again) |
| `POST /api/v1/interview/respond` | `{assessmentId, turn, answer}` | 200 `InterviewStepOut` | 409 `INTERVIEW_OVER`; 409 `not_the_open_turn` (a different answer to a closed turn, or the wrong turn); 409 `not_submitted`; 409 `step_running`; 503 (answer stored, next question missing: `POST /interview/question` or the same answer again) |
| `POST /api/v1/interview/question` | `{assessmentId}` | 200 `InterviewStepOut` | 409 `not_submitted`; 409 `step_running`; 503 |
| `POST /api/v1/assessment/report` | `{assessmentId}` | 200 `ReportOut` | 409 `interview_not_finished`; 409 `step_running`; 503 |
| `POST /api/v1/assessment/feedback` | `{assessmentId}` | 200 `FeedbackOut` | 409 `report_missing`; 409 `step_running`; 503 (the report stays stored and is never graded again) |
| `POST /api/v1/assessment/abandon` | `{assessmentId}` | 200 `AssessmentOut` (`status: "abandoned"`) | 409 `finished` (already passed or not passed) |
| `POST /api/v1/certificate/generate` | `{assessmentId}` | 201 issued, 200 the same certificate again | 404; 409 `CERTIFICATE_NOT_ELIGIBLE` + `reason` (`not_finished`, `not_passed`, `interview_not_finished`, `report_missing`); 409 `CANDIDATE_NAME_REQUIRED`; 409 `CANDIDATE_NAME_NOT_CERTIFIABLE` + `rule` |

The 409s shown only by their reason are all `ASSESSMENT_STEP_CONFLICT`. Every POST and GET above can also
answer 401, 403, 404 and 503 as described under "Rules for every route below".

`telemetry` is `{pasteCount, pastedSnippets (at most 20, each up to 2000 characters), tabSwitches,
timeSpentSeconds}`. Malformed telemetry is dropped and the submission goes on (BR-005). Send what the browser
recorded and never block a submission on it.

Calling the same step again is always safe. The same `generate` while one assessment is in progress answers
409 with its id; open that one. The same `submit` with the same solutions returns the stored result without
running them again. The same `respond` with the same answer resumes. The same `report` or `feedback` returns
what is stored.

## The flow on screen

1. Generate and keep `assessmentId`. On 409 `ASSESSMENT_IN_PROGRESS`, open the assessment it names.
2. Show `scenario`, then each part's `statement`, `tables` and an editor seeded with `starterCode`.
3. Submit every part's query in one call, in part order. Show `submission.parts[i].result` and the counts.
4. Show `question`. Send each answer with its `turn` until `interviewFinished` is true.
5. Request the report, then the feedback, as two separate calls.
6. Certificate: until D-03 stores a pass, every stored assessment answers `CERTIFICATE_NOT_ELIGIBLE` with
   `not_finished`. Show that as "no certificate yet", never as an error.

## What the BFF has today

On the real API (`apps/web/src/server/api/routers/assessment/`):

- `startAssessment {track}` → `POST /challenge/generate`. Answers `{status: "started", assessmentId}`, or the
  two BR-014 refusals the candidate acts on as outcomes: `{status: "in_progress", assessmentId}` (open that
  one) and `{status: "waiting_period", opensAt}`. Every other refusal (track unavailable, BR-010's limit, no
  AI) stays an error with FastAPI's code (`ERROR_MESSAGES` has the pt-BR text).
- `getInterview {sessionId}` → `GET /assessment/{id}`, as `Interview`: `question` (the open turn: `number`
  is the turn, `quotedCode` the citation's snippet, `text` the question), `finished` (FastAPI marked the
  interview finished, or the assessment already ended, e.g. abandoned: the results are next), `waiting` (the
  solution is in, no question is open: the AI failed to write it) or `not_submitted` (the challenge first).
  A read only: it never asks for a question.
- `answerQuestion {sessionId, answer}` → reads the assessment, then `POST /interview/respond` to the turn
  FastAPI has open. Waiting or not submitted, the answer is not sent: `POST /interview/question` instead
  (FastAPI writes the missing question, or refuses with `not_submitted`). After the end it answers the turn
  after the last, which FastAPI refuses with `INTERVIEW_OVER`. A 503 is an error: the answer may be stored,
  and the next `getInterview` says `waiting`; the same answer again resumes it.
- `askQuestion {sessionId}` → `POST /interview/question`, for `waiting`. A step still running is a 409
  `ASSESSMENT_STEP_CONFLICT` and no AI a 503, both errors: the same call resumes.
- `getChallenge {sessionId}` → `GET /assessment/{id}`, as `Challenge`: `open` with the scenario and each part
  (numbered in submission order: statement, starter code, visible tables with their rows), `submitted` (a
  solution is stored: the interview is next) or `ended` (the assessment is no longer in progress: the results
  are next). Parsed strictly: a part with any other field (an expected solution, a hidden dataset) or a
  TypeScript part is a 502, never forwarded.
- `submitSolution {sessionId, solutions}` → `POST /challenge/submit`, the solutions in part order and nothing
  else. Answers `submitted`, or the conflicts as outcomes: `already_submitted` (other solutions were stored
  first: the interview goes on with those), `finished`, and `running` (`step_running`: the screen's hook sends
  the same solutions again after 1.5 s, up to five times). A 503 is read again from the stored assessment:
  `submitted` when the solutions are stored (the interview then waits for its first question), otherwise the
  503 stays an error. No telemetry is sent yet (BR-005).
- `getResults`, `requestReport`, `requestFeedback`: the results page (unchanged).
- `abandonAssessment {sessionId}` → `POST /assessment/abandon`: `{status: "abandoned"}`, or
  `{status: "conflict", reason: "finished"}` for an assessment that already ended.

The browser sees FastAPI's error code (`data.apiCode`), not its `reason`, so each state a screen acts on is
an outcome or an `Interview` state, never only an error.

The challenge screen shows one tab per part, each with the part's statement and tables beside its own editor,
and sends every part in one submission; then it opens the interview. Not built on the screens: a start
button; an abandon action; the submission's per-part results and counts. A citation's `part` and line range are not in `Interview`
yet: the screen shows only the snippet.

`deadline` does not exist in the API: no challenge time limit has been decided.
