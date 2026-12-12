# Assessment release readiness

What stands between the integrated assessment (branch `feat/ai-integration`) and a release, checked on
2026-12-11. It lists what was verified, the exact changes once D-03 and D-11 are decided, the merge order with
the open pull requests, and what the web still needs. It decides nothing: every policy below is named by its
open decision in [PRD.md](PRD.md), never given a value.

## Verified

- **Docker images.** Both Dockerfiles build (`apps/api`, `apps/web`; Docker 29). The API image runs
  `alembic upgrade head` with prod settings as uid 10001, the way Railway's pre-deploy command runs it: it reaches
  the head, `alembic check` finds nothing, and a second run changes nothing. Served in prod mode:
  - `/health` answers 200 and `/docs` 404;
  - the certificate route answers 404 `no-store` for an unknown hash;
  - the assessment routes answer 503: D-11 is unset and no AI key is set, so they fail closed;
  - sign-up answers 503 without Resend;
  - `/srv` is not writable.
- **SQL in the image.** In the API image, as its non-root user, the SQL child runs a query, refuses a file read
  and a URL read (`forbidden`) and kills a runaway query at its time limit (ADR 0002).
- **Web image.** Served on Node 24 as uid 1000 against the API container:
  - `/` redirects to `/login`;
  - an unknown certificate id renders "not found" with `noindex` from the API's answer;
  - a malformed id gets the proxy's 404;
  - `/api/v1` proxies to FastAPI.
- **Migration chain.** One head on this branch. Merged onto PR #28's chain, it gives the result in "Merge order"
  below: a database at PR #28's head, with a row in it, upgrades to the models of this branch, `alembic check`
  finds nothing, and downgrade to base and upgrade again both pass (PostgreSQL 16, a disposable database).
- **CI jobs, replayed locally.** The two new jobs in `.github/workflows/ci.yml` were replayed with their own
  commands and report script against local PostgreSQL 16 and Redis 7, and Chromium:
  - `api (PostgreSQL, Redis, live BFF)`: 407 passed, 10 per-dialect skips;
  - `web (browser end to end)`: both suites passed;
  - a suite skipped for a missing variable fails the report.

  They have not run on GitHub: nothing was pushed.
- **Workflow lint.** actionlint 1.7.12, with shellcheck 0.11.0 and pyflakes on the `run:` scripts, finds nothing
  in the three workflows (2026-12-11, at ab3ad3e).
- **Not verified.** The images were not run on Railway. No real AI provider was called.

## Production configuration

The API refuses to boot in prod without `DATABASE_URL`, `REDIS_URL`, `FRONTEND_ORIGINS`, a `SECRET_KEY` of 32 or
more characters and `COOKIE_SECURE=true`. These are on or off by configuration, and answer 503 while off:

| Feature | Needs | Off means |
|---|---|---|
| E-mail sign-up and reset | `RESEND_API_KEY` and `EMAIL_FROM` (D-07) | auth answers 503 in prod |
| Google, GitHub login | each provider's id and secret, and `PUBLIC_WEB_URL` (https) | only e-mail login |
| AI | `GEMINI_API_KEY` + `GEMINI_MODEL` and/or `GROQ_API_KEY` + `GROQ_MODEL`, and Redis | assessments 503 |
| Assessments | the above and `ASSESSMENT_RETRY_WAIT_DAYS` (D-11) | assessments 503 in prod |
| Migrations | the same settings as the app: `alembic upgrade head` reads them through `src.config` | the pre-deploy step fails |

`DATABASE_URL` uses the asyncpg driver (`postgresql+asyncpg://`). The web reads `API_URL`, `PUBLIC_ORIGIN` and
`REDIS_URL` per request, none at build time. uvicorn's access log writes each request's path, the certificate
hash included (ADR 0004 accepts it only with restricted log access, which nothing sets up yet, D-04).

## When D-03 is decided

D-03 fixes the weights, the Independence Score formula and the minimum score. Today nothing stores `passed` or
`not_passed`, so every certificate request answers `not_finished`. These parts are already done and stay as they
are:

- the database accepts both values (`ck_assessments_status`), and requires `ended_at` once an assessment ends
  (`ck_assessments_ended_when_finished`);
- certificate eligibility reads the stored status and never recomputes it
  (`domain/policies/certificate_eligibility.py`);
- the certificate record keeps the three scores (ADR 0004).

The certificate contract does not change unless D-03 also wants a final score printed on the certificate. That
would change the record format of ADR 0004, and so its hash, so it needs an amendment to that ADR first.

**When the assessment ends: option A, proposed.** Every write needs the assessment in progress, the feedback
included, so the point where the status is stored decides whether feedback can still be written. Option A was
adopted on 2026-12-11 as the proposed completion policy: the assessment ends atomically when its accepted
feedback is stored. It is not implemented, and it takes effect only with D-03's formal approval; until then
nothing stores `passed` or `not_passed`. Option B is kept below as the alternative that was considered.

- **A, with the feedback (proposed).** The outcome is stored in the same conditional UPDATE that stores the
  feedback.
  - What stays the same: the rule that a finished assessment never changes (BR-008) and the web; the results
    page reads the status again after each step and shows the certificate block once it is `passed`.
  - The cost: a candidate whose feedback never gets written cannot be certified until it is. The candidate can
    retry the step, or abandon.
- **B, with the report.** The outcome is stored with the scores. The feedback route and its store write must
  then accept a finished assessment, and the web's `needsFeedback` must stop requiring `in_progress`. This
  loosens the write rule for one column, so BR-008's wording needs to say so.

The changes, written for option A (B's differences in brackets):

1. A pure policy in `apps/api/src/domain/policies/` that maps the stored facts (the three scores, each part's
   tests passed and total, the executions) to `passed` or `not_passed`, with D-03's values and their tests.
2. If D-03's Independence Score formula combines the AI's proposal with executions or telemetry,
   `application/services/grading.py` computes it after validation; the AI still only proposes (BR-007).
3. `AssessmentStore.record_feedback` [B: `record_report`] takes the outcome and sets `status` and
   `ended_at` in the same statement, under its current conditions. `AssessmentLifecycle.feedback` [B: `report`]
   computes the outcome before writing.
4. Tests:
   - the BR-008 issue test in `tests/test_assessment_lifecycle_api.py` stops writing the pass by hand and reaches
     it through the routes;
   - a not-passed assessment starts the D-11 wait;
   - the results BFF live test expects `passed` and then an issued certificate.
5. PRD: BR-007 and BR-008 get the values, and the grading, results and certificate tasks are ticked. AGENTS.md
   rows BR-006 and BR-008 under "What must never break".

No migration is needed unless D-03 stores a final score.

## When D-11 is decided

The wait is already built: it counts from the last `not_passed` or `abandoned` assessment on the same track
(BR-014, `last_not_passed_end`). The change is configuration and docs:

1. Set `ASSESSMENT_RETRY_WAIT_DAYS` on the API service. Until it is set, prod answers 503 on every assessment
   route.
2. Record the value in D-11 and in BR-014's rule, and update Step 2's status in the PRD.
3. If D-11 decides a unit other than whole days, the setting's type changes (`config.py`, `main.py`) with its
   tests.

## Merge order

PR #28 (database migrations) and PR #27 (certificate issue) target `main`. This branch already contains PR #27's
head (3a61f31) and adds the assessment lifecycle. PR #28's own revisions follow its baseline, and AGENTS.md's
"Migrations" says the second branch to land renumbers onto the first:

1. PR #28 lands first, with `0001` (accounts) and `0002` (certificates, without a foreign key). A revision that
   reached `main` is never edited.
2. This branch, rebased on it, replaces its own `0001_accounts`, `0002_assessments` and `0003_certificates` with:
   - `0003`: `accounts.name VARCHAR(120) NULL`;
   - `0004`: `assessments`, `interview_turns`, their indexes and the foreign key
     `fk_certificates_assessment_id`;
   - this branch's `tests/test_migrations.py` merged into PR #28's: the heads and tables move to `0004`.
3. Before deploying `0004`, `SELECT count(*) FROM certificates` must be 0. Nothing issues on `main`, so it should
   be. If it is not, the foreign key fails, the transaction leaves nothing behind and the deploy stops.

The trial above ran exactly this chain: PR #28's two revisions as published at e94042b, then these two.

## PR #17 reconciliation (mandatory)

PR #17 (`feat/data-engineer-step2`, head ac62553) cannot merge as it is. Before it lands, or before any part of it
lands:

- **Remove `66ee0696be43_create_accounts_table.py`.**
  - It is a second root revision, so `alembic upgrade head` would see two heads and fail.
  - It creates `accounts` with `password_hash NOT NULL`, which breaks Google and GitHub login (BR-016), and
    without the sign-in CHECK, the Google and GitHub columns or `name`.
  - It creates `certificates` again.
  - It adds three tables nothing in the integrated code uses (`challenges`, `attempts`, `interviews`).
- **Drop the models and repositories for those three tables.** `ChallengeRow`, `AttemptRow`, `InterviewRow` and
  their synchronous `Session` repositories duplicate `assessments` and `interview_turns`. The engine is async
  (ADR 0006).
- **Do not restore `presentation/api/v1/submit.py`.**
  - It runs candidate SQL in the API process, which ADR 0002 refuses.
  - It returns the exception message in the response, which AGENTS.md forbids.
  - The isolated executor and `POST /challenge/submit` replace it.
- **Revert the incidental edits.**
  - `from typing import Any` in `execution/sandbox.py` (no `Any`);
  - the empty `_Engine` and `_Connection` classes in `tests/test_disposable_postgres.py`;
  - the `.gitignore` the diff shows as binary;
  - `.clinerules/01-context.md`, unless the team wants it.
- **What is worth keeping** goes in as a new change on top of the integrated code, through its ports and with
  tests: the Data Engineer generation and execution ideas map onto `GeminiChallengeService` and the child-process
  executor.

## The web's remaining work

The API side of the assessment is done and tested over HTTP (contract in [assessment-api.md](assessment-api.md)).
The web still needs:

1. **The challenge screen.** It shows the parts: each part's statement, tables and editor, and sends one
   solution per part (`solutions`). `getChallenge` and `submitSolution` still answer sample data.
2. **Interview procedures.** `respond` (one answer per turn) and `question` (to ask again after a 503), with the
   question's citation shown as a line range of the candidate's part (`citation.part`, `lineStart`, `lineEnd`).
3. **Start and abandon** through `POST /challenge/generate` and `POST /assessment/abandon`. The web turns the
   BR-014 refusal (waiting period, one in progress) into a pt-BR message from `errorCodes.ts`.
4. **Pending states for every AI step.** These follow the results page:
   - a 503 or 504 is pending, and the same call resumes it;
   - `ASSESSMENT_STEP_CONFLICT` with `step_running` is pending;
   - any other conflict reloads the assessment.
5. **Tests.** A live BFF test per procedure, like `tests/assessmentResultsApi.integration.test.ts`, with the
   scripted API (`apps/api/tests/scripted_api.py`).

The results page is done for every status. Once D-03 stores `passed`, it shows the certificate block without a
change.
