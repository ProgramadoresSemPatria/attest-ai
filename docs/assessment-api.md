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
- JSON fields on the challenge, interview and assessment routes are snake_case. The certificate and account
  routes stay camelCase. Request bodies reject unknown fields with 422 `VALIDATION_ERROR`, except
  `POST /challenge/submit`, which ignores them (BR-004: a result the browser claims is never read).
- Every error uses the shared body: `{"error": {"code", "message", ...}}`. Some refusals add a field, listed
  below in snake_case. Each code has its pt-BR message in `apps/web/src/constants/errorCodes.ts`.
- Ownership: an assessment that belongs to another account, or that does not exist, answers the same 404
  `NOT_FOUND`. The BFF must not tell the two apart.
- Timeouts toward FastAPI: 150 s for `POST /challenge/generate`, 60 s for `POST /challenge/execute` and
  `/challenge/submit`, 70 s for `POST /assessment/{id}/report` and `/feedback`, 10 s for every other call
  (`LONG_REQUEST_TIMEOUTS_MS` in `apps/web/src/server/utils/fastapi/config.ts`, mirrored in
  `apps/api/src/presentation/api/ai_deadline.py`).
  An interview question runs inside an 8 s deadline (`route_ai_operation`), the grade and the feedback inside
  60 s (`grading_ai_operation`); the tests of a submission run outside both.
- 503 `SERVICE_UNAVAILABLE` means "retry the same call", never a refusal. What was already done stays stored,
  and the same request resumes it.
- A 409 `ASSESSMENT_STEP_CONFLICT` with `reason: "step_running"` means another request for the same
  assessment holds the step lease: it is running the solution or waiting on the AI. Retry the same call after
  1 to 2 s; the retry returns what that request stored. The lease expires on its own after 90 s.

## Statuses

`status` is one of eight values, stored by FastAPI. The web never derives a pass from scores.

| Status | Meaning | Next |
|---|---|---|
| `generating` | The challenge is being written; never listed. | `in_progress`, or discarded after 5 min |
| `in_progress` | The candidate solves the challenge until `deadline` (plus a 30 s grace for the submission). | `submitted`, `not_passed` (no part answered, or the time ran out), `abandoned` |
| `submitted` | Stored submission, no question asked yet. | `interviewing` |
| `interviewing` | A question is open. | `pending` |
| `pending` | The interview ended; the grade waits for an AI. Each read of the assessment, or a report request, tries again (BR-018). | `passed`, `not_passed`, `abandoned` |
| `passed`, `not_passed` | The grade is stored with `ended_at`. Feedback can still be written. | final |
| `abandoned` | The candidate left; counts as not passed. | final |

A finished assessment (`passed`, `not_passed`, `abandoned`) starts the 7-day wait on its track
(`ASSESSMENT_WAIT_DAYS`, BR-014). One that did not pass (`not_passed`, `abandoned`) also starts a 7-day wait
on every other track (`ASSESSMENT_OTHER_TRACKS_WAIT_DAYS`). Both answer 409 `ASSESSMENT_WAITING_PERIOD`.

## Shapes

```text
AssessmentOut {
  id, track: "data_engineer" | "ai_engineer" | "full_stack_engineer", status (above),
  started_at, deadline | null, ended_at | null,
  not_passed_reasons: ("time_over" | "nothing_answered" | "few_solved_parts" | "low_reasoning" | "low_final_score")[],
                                 // empty unless status is not_passed; the first two come alone, with no report
  scenario | null,
  parts: Part[],                 // in order; never the expected solution, hidden data or prepared questions
  submission: SubmissionOut | null,
  turns: TurnOut[],
  questions_total: int,          // 0 (no part answered), 2 (one part answered) or 3
  interview_finished: bool,
  report: ReportOut | null,
  feedback: FeedbackOut | null
}
Part =
  | {kind: "sql", statement, starter_code, tables: [{name, columns: [{name, sql_type}], rows: (string|null)[][]}]}
  | {kind: "typescript" | "python", statement, starter_code,
     files: [{path, content}], visible_tests: [{path, content}]}
SubmissionOut { parts: [{part, code, answered, visible_pass, visible_error | null, hidden_passed, hidden_total}],
                executions, submitted_at }
TurnOut { turn, part, question, source: "ai" | "prepared",
          citation: {line_start, line_end, snippet} | null,   // null for a prepared question; lines are the part's own
          answer | null }
ReportOut { technical_score, reasoning_score, independence_score, final_score, passed }   // integers 0 to 100
FeedbackOut { strengths: [{text, evidence}], mistakes: [{text, evidence}], improvements: [{text, evidence}],
              recommendations: string[] }
InterviewStepOut { assessment: AssessmentOut, question: TurnOut | null, interview_finished }
AccountAssessmentsOut {
  current: SummaryOut | null,    // the one not finished, if any
  history: SummaryOut[],         // newest first
  tracks: [{track, availability: "open" | "unavailable" | "in_progress" | "waiting",
            opens_at | null, assessment_id | null}],
  wait_days: {same_track, other_tracks}   // BR-014 in days: after any outcome; only after not passing
}
SummaryOut { id, track, status, started_at, deadline | null, ended_at | null, has_report }
ExecuteOut { visible_pass, error | null, rows: (string|number|boolean|null)[][] | null, truncated }
```

`has_report` says the grade is stored. A certificate is not part of these shapes: list the account's own
certificates with `GET /api/v1/account/certificates` (below). A passed
assessment may have none yet: issue is on request, and asks for the name first.

## Routes

| Route | Body | Success | Refusals |
|---|---|---|---|
| `POST /api/v1/challenge/generate` | `{track}` | 201 `AssessmentOut` | 422 `CHALLENGE_TRACK_UNAVAILABLE`; 409 `ASSESSMENT_IN_PROGRESS` + `assessment_id`; 409 `ASSESSMENT_WAITING_PERIOD` + `opens_at`; 429 `TOO_MANY_ATTEMPTS` (20 per IP per hour); 503 (nothing kept: start again) |
| `GET /api/v1/assessment` | none | 200 `AccountAssessmentsOut` | |
| `GET /api/v1/assessment/{id}` | none | 200 `AssessmentOut` (as stored: a pending one is graded only by `/report`) | 404 |
| `POST /api/v1/challenge/execute` | `{assessment_id, part (1 to 3), code (up to 300 000 chars)}` | 200 `ExecuteOut` (visible data only, at most 100 rows) | 409 `ASSESSMENT_FINISHED`; 422; 429 `TOO_MANY_ATTEMPTS` (30 runs per assessment); 503 |
| `POST /api/v1/challenge/submit` | `{assessment_id, parts: string[] (one per part, blank allowed, up to 300 000 chars each), telemetry?}` | 200 `InterviewStepOut` (first question, or `interview_finished` with status `not_passed` when no part was answered) | 409 `ASSESSMENT_FINISHED` (past the deadline and its grace, or ended); 422 `VALIDATION_ERROR` (not one code per part); 409 `already_submitted` (different codes after one was stored); 409 `step_running`; 503 (executor busy or a broken part: nothing stored, submit again) |
| `POST /api/v1/interview/respond` | `{assessment_id, turn, answer (1 to 4000 chars)}` | 200 `InterviewStepOut` | 409 `INTERVIEW_OVER`; 409 `not_the_open_turn`; 409 `not_submitted`; 409 `ASSESSMENT_FINISHED`; 409 `step_running` |
| `POST /api/v1/interview/question` | `{assessment_id}` | 200 `InterviewStepOut` | 409 `not_submitted`; 409 `step_running` |
| `POST /api/v1/assessment/{id}/report` | none | 200 `ReportOut` | 409 `interview_not_finished`; 409 `report_missing` (no grade will come: abandoned, or nothing answered); 409 `step_running`; 503 (still pending) |
| `POST /api/v1/assessment/{id}/feedback` | none | 200 `FeedbackOut` | 409 `report_missing`; 409 `finished`; 409 `step_running`; 503 |
| `POST /api/v1/assessment/{id}/abandon` | none | 200 `AssessmentOut` (`status: "abandoned"`) | 409 `ASSESSMENT_FINISHED` |
| `POST /api/v1/certificate/generate` | `{assessmentId}` | 201 issued, 200 the same certificate again (`{certificateHash, certificate: {candidateName, track, issuedAt}}`, no scores, BR-009) | 404; 409 `CERTIFICATE_NOT_ELIGIBLE` + `reason` (`not_finished`, `not_passed`, `interview_not_finished`, `report_missing`); 409 `CANDIDATE_NAME_REQUIRED`; 409 `CANDIDATE_NAME_NOT_CERTIFIABLE` + `rule` |
| `GET /api/v1/account/certificates?limit=&cursor=` | none (`limit` 1 to 50, default 20; `cursor` the previous page's `nextCursor`) | 200 `{items, nextCursor}`: the account's own certificates, newest first (issue time, then hash); each `{integrity: "valid", certificateHash, assessmentId, track, issuedAt}` when its stored record recomputes to its hash, else `{integrity: "invalid", certificateHash, assessmentId}`; `nextCursor` null on the last page; none issued is `items: []` | 422 `VALIDATION_ERROR` + `fields` (`limit` out of range; `cursor` malformed or not from this account's list, one answer for both); 503 without a database; 500 on a storage failure: never an empty list |

The 409s shown only by their reason are all `ASSESSMENT_STEP_CONFLICT`. Every route above can also answer
401, 403, 404 and 503 as described under "Rules for every route below".

`telemetry` is `{paste_count, pasted_snippets (at most 20, each up to 2000 characters), tab_switches,
time_spent_seconds}`. Malformed telemetry is dropped and the submission goes on (BR-005). Send what the browser
recorded and never block a submission on it.

Calling the same step again is always safe. The same `generate` while one assessment is in progress answers
409 with its id; open that one. The same `submit` with the same codes returns the stored result without
running them again. The same `respond` with the same answer resumes. The same `report` or `feedback` returns
what is stored.

## Submission and interview rules

- A part left blank, or equal to its starter code, is unanswered: none of its hidden tests passes and no
  question is asked about it.
- One answered part gives 2 questions, two or three give 3. The AI never ends the interview early.
- With no AI answering, the interview asks the parts' prepared questions, one per answered part before a
  second for any; such a turn has `source: "prepared"` and no citation.
- The grade: technical competence from the hidden tests, reasoning and Independence from the AI, the final
  score and the pass rule of BR-007. It ends the assessment. The feedback comes after it, also once ended.

## The flow on screen

1. Read `GET /assessment` for the dashboard: the current assessment and each track's availability.
2. Generate and keep `id`. On 409 `ASSESSMENT_IN_PROGRESS`, open the assessment it names.
3. Show `scenario`, then each part by its `kind`, with an editor seeded with `starter_code`. Show the time
   left from `deadline`; `/challenge/execute` runs one part on its visible data.
4. Submit every part's code in one call, in part order, blank for a part left out.
5. Show `question`. Send each answer with its `turn` until `interview_finished` is true.
6. Open the results: `pending` shows "being graded" and retries the report; `passed` and `not_passed` show
   `report` and request the feedback.
7. Certificate: for `passed`, request it; `CANDIDATE_NAME_REQUIRED` asks for the name first. A passed
   assessment with no certificate yet is normal: offer to issue it.

## What the BFF has today

Every assessment procedure in `apps/web/src/server/api/routers/assessment/` reads this contract: `getOverview`
(the account's list), `startAssessment`
(generate), `getChallenge` (the assessment's `parts` mapped by `kind`), `runPart` (execute), `submitSolution`
(every part's code, blank included, and the browser's telemetry, dropped when malformed, BR-005), `getInterview`, `answerQuestion` (the
screen's `number` sent as `turn`), `askQuestion`, `getResults`, `requestReport`, `requestFeedback` and
`abandonAssessment`. Each parses its answer strictly (`apps/web/src/schemas/assessmentJourney.ts` and
`assessmentResults.ts`) and hands the browser camelCase. `getOverview` reads `GET /assessment` into the
dashboard's view (`apps/web/src/schemas/dashboard.ts`): a current assessment outside the four open statuses, a
history entry not finished or without its end, or a waiting track without its date is a bad response, never
dropped.
