# Real-provider smoke test

This is a controlled, manual run of one whole assessment against the real Gemini and Groq models. It uses
synthetic data on a local stack. It answers what the automated tests cannot:

- whether the real models' output passes the validators;
- whether each interview question fits its 8 s deadline, and the grade and the feedback their 60 s;
- whether the questions, scores and feedback are grounded in the submitted code.

Nothing in CI or `pytest -q` calls a provider. This procedure is the only place real calls happen, and
someone runs it on purpose.

## Before you start

- **Approval.** The run spends provider quota on the project's keys. The person who owns those keys approves
  each run. Run it from a developer machine, never from CI and never against a deployed environment.
- **Keys.** Use keys made for testing, with a low quota, never the production keys. Export them in the
  shell that starts the API. Never write them to a file in the repository, never paste them into a command
  line that the shell history keeps, and never print them. `.env` is not used.
- **Synthetic data only.** Use one e-mail address on a domain nobody receives (`smoke-<date>@example.invalid`)
  and a password generated for the run. Use the name `Smoke Test Candidate`. Write answers yourself; never
  paste real candidate content or personal data. Everything sent in the run goes to the providers.
- **Disposable stores.** Use a throwaway PostgreSQL 16 database and a throwaway Redis 7 instance, bound to
  `127.0.0.1`, both deleted afterwards.

## Limits for the run

Set these environment variables for the API so that a mistake costs little:

| Variable | Value | Why |
|---|---|---|
| `ENVIRONMENT` | `dev` | e-mail codes are printed to the API log, so no mailer is needed |
| `AI_CALLS_PER_ASSESSMENT` | `30` (the default) | caps every call of the one assessment, retries and fallbacks included (ADR 0001) |
| `GEMINI_CALLS_PER_MINUTE`, `GROQ_CALLS_PER_MINUTE` | `8`, `25` (the defaults) | the per-minute budget |
| `ASSESSMENT_RETRY_WAIT_DAYS` | `0` | lets an abandoned run be followed by a new one |
| `SQL_MAX_CONCURRENT_RUNS` | `1` | one execution at a time |

One assessment makes at most these AI calls:

- 1 for generation;
- up to 3 questions;
- 1 for grading;
- 1 for feedback;
- each of those retried at most 2 more times per provider.

The per-assessment cap stops anything past 30.

## Steps

From `apps/api` with the virtualenv active:

1. Start the stores and apply the schema:
   - Set `DATABASE_URL` to the throwaway database and `REDIS_URL` to the throwaway Redis.
   - Run `ENVIRONMENT=dev alembic upgrade head`.
   - Then run `alembic check`. It must report no new operations.
2. Start the API with the keys and model ids set: `GEMINI_API_KEY`, `GEMINI_MODEL`, `GROQ_API_KEY` and
   `GROQ_MODEL`. Use `fastapi run src/main.py` and keep its log in a file outside the repository.
3. Create the synthetic account:
   - `POST /api/v1/auth/sign-up` with the synthetic e-mail and password.
   - Read the code from the API log.
   - `POST /api/v1/auth/verify-email`.
   - Keep the session cookie in a cookie jar outside the repository.
   - `PUT /api/v1/account/name` with `Smoke Test Candidate`.
4. Run the assessment through the routes in [assessment-api.md](assessment-api.md) and time each call:
   - Generate a Data Engineer challenge.
   - Read it, and write a correct query and a deliberately wrong query, one per part.
   - Submit, answer each question in 2 or 3 sentences, then request the report and the feedback.
   - Request the certificate. It must answer 409 `CERTIFICATE_NOT_ELIGIBLE` with `not_finished`, because no
     pass is ever stored (D-03).
5. Repeat step 4 with Gemini off (unset `GEMINI_API_KEY` and restart). Groq alone must carry every step (ADR
   0001 fallback). Repeat it once more with Groq off.
6. Clean up:
   - Abandon any assessment still in progress.
   - Stop the API.
   - Delete the database and the Redis instance.
   - Delete the cookie jar and the log once the results are recorded.

## Pass criteria

Record each criterion as passed or failed, with the timing or count it rests on. Do not record any
generated content.

- Every step answers within the BFF's 10 s, measured as wall time per call. Record each step's time. A step
  that answers 503 counts as a failure only if retrying it also answers 503.
- The AI writes the challenge in at least two of three tries. A Blueprint takes over without an error when the
  AI gives none in 20 s or its challenge fails the check (BR-002), so a 201 alone does not prove the AI worked:
  count the log's "no AI challenge for <track>, using Blueprints", which names the reason's class.
- No AI output is used unvalidated. Count the validator's rejections in the log, which records only their
  reason and rule. A rejection followed by a valid retry is fine.
- Every question cites lines of the submitted query, and the 2nd covers a pasted snippet when telemetry
  reports one. Check this by reading the stored turns.
- The scores are three whole numbers from 0 to 100, and the correct part's evidence quotes the code.
- The feedback has the four parts. It holds no code block and no line of the expected solution: compare it
  with the challenge, which you can read in the database.
- The responses and the API log never contain an expected solution, a hidden dataset, a prepared question,
  the password, a code or the session token.

## Recording the result

Write the date, the model ids, the per-step timings, the pass or fail of each criterion, and the number of
AI calls the run made. The number of calls is the Redis counter whose key ends in `ai_calls:<assessmentId>`
(the counter adds a prefix), read before Redis is deleted. Put this in the PR or task that asked for the run.

Never record generated challenges, questions, answers, scores or feedback text: they come from synthetic
data, but they are model output that nobody has reviewed. A failed criterion is a defect to fix, not a
number to tune: never raise a deadline to pass a step that does not fit; split the step instead.
