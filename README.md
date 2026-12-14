# attest.ai

Technical certification based on evidence. The candidate solves a challenge made for them, defends their own decisions in an AI interview, and gets a certificate that any recruiter can check.

attest.ai is a proof of concept. Its screens are in Brazilian Portuguese; its code and docs are in English.

## The problem

A recruiter cannot tell someone who understands the solution they delivered from someone who copied it or had an AI write it. Fixed-answer tests leak, and course certificates prove attendance, not competence.

attest.ai checks two things: that the code works, and that the candidate can explain it.

## How it works

1. **Pick a track:** Data Engineer (SQL), AI Engineer (Python) or Full Stack Engineer (TypeScript).
2. **Solve the challenge.** Each assessment gets its own scenario, names and data. The candidate has 60 minutes, in fullscreen with the camera on. The only reference allowed is the track's official documentation, opened inside the assessment: beside the editor on wide screens, a tab on phones. No AI assistants, web search or other tabs.
3. **Defend it.** An AI asks 2 or 3 questions about the code that was submitted.
4. **Get the report:** three private scores and written feedback.
5. **Get the certificate,** if the assessment passed. Its link and QR Code open a public page that shows the name, the track and the date, never the scores.

| Score | Weight | Who decides it |
|---|---|---|
| Technical competence | 30% | The server, from hidden tests |
| Reasoning | 45% | The AI, citing the candidate's code or answers |
| Independence | 25% | The AI, citing the candidate's code or answers |

Passing takes a final score of 70, a reasoning score of 60 and a minimum number of solved parts. After an assessment ends, the same track opens again in 7 days.

### What the browser checks

- **Camera and fullscreen.** Starting an assessment needs a camera, and the challenge and the interview open in fullscreen. The camera is only a local preview: no frame is recorded or leaves the browser. Leaving fullscreen or the tab covers the assessment until the candidate returns, and the time keeps running. Browsers without fullscreen, such as the iPhone's, keep only the camera and the tab check.
- **Telemetry.** The browser records each paste into the editor, with the pasted text, each time the candidate leaves the page, and the time spent, and sends them with the submission. The interview uses them to ask about what was pasted.

## Architecture

![Architecture in four layers: the Next.js web server with tRPC, a proxy and public pages; the FastAPI backend; data and sandbox; external services](docs/assets/architecture.svg)

- **The browser never calls the API.** It talks to the Next.js server, and only that server calls FastAPI. Almost everything goes through tRPC; the proxy carries the Google and GitHub login, which needs full page redirects ([ADR 0005](docs/adr/0005-the-browser-talks-to-trpc-in-next-and-only-next.md)).
- **The server decides every result.** The browser sends code, answers and telemetry; a score or test result it sends is ignored.
- **AI output is checked before it counts.** An answer outside the expected format is discarded and requested again. Each provider is the other's fallback ([ADR 0001](docs/adr/0001-dual-ai-gemini-generates-and-grades-groq-interviews.md)).
- **A failure never passes anyone.** With both AIs down, challenges and questions come from a prepared catalog, and the grade waits until an AI answers.
- **A certificate never changes.** Its identifier is a SHA-256 hash of its record, recomputed on every check ([ADR 0004](docs/adr/0004-certificate-id-is-a-salted-sha-256-hash.md)).

### Where the candidate's code runs

Never in the browser. Running or submitting takes the same path on every track: browser, tRPC, API, runner. Only the runner changes.

| Track | Runner | Where it is |
|---|---|---|
| Data Engineer | DuckDB, in memory | A child process on the API's own server, with no secrets, files or network ([ADR 0002](docs/adr/0002-candidate-sql-runs-in-in-memory-duckdb.md)) |
| AI Engineer | pytest | A Railway Sandbox, destroyed after the run ([ADR 0011](docs/adr/0011-python-and-typescript-run-in-a-railway-sandbox.md)) |
| Full Stack Engineer | Vitest | A Railway Sandbox, destroyed after the run |

"Run" uses only the visible data or tests. Submitting also uses the hidden ones, and only their count comes back.

### An assessment, step by step

```mermaid
sequenceDiagram
    actor C as Candidate
    participant W as Web and BFF
    participant A as API
    participant I as Gemini and Groq
    participant R as Code runner
    participant P as PostgreSQL

    C->>W: Picks a track
    W->>A: Start the assessment
    A->>I: Write a challenge
    I-->>A: Challenge, or the catalog fills it
    A->>R: Check that its solution runs
    A->>P: Store the challenge
    A-->>C: Statement and starter code only

    C->>A: Submits the code
    A->>R: Run the hidden tests
    R-->>A: Tests passed per part
    loop 2 or 3 questions
        A->>I: Ask about the submitted code
        A-->>C: Question
        C->>A: Answer
    end

    C->>A: Opens the results
    A->>I: Score reasoning and independence
    A->>P: Store the grade
    A-->>C: Report and feedback
    C->>A: Asks for the certificate, if passed
    A->>P: Store the sealed certificate
    A-->>C: Certificate with link and QR Code
```

The candidate's requests always go through the web; the diagram skips that hop after the first one. Submissions with no part answered end there, with no interview.

### Inside the API

Dependencies point inward only, and `lint-imports` fails the build when one does not ([ADR 0003](docs/adr/0003-layered-api-domain-application-infrastructure-presentation.md)).

```mermaid
flowchart LR
    presentation["presentation<br/>routes, request and<br/>response schemas"]
    infrastructure["infrastructure<br/>PostgreSQL, Redis, AI,<br/>code execution, e-mail"]
    application["application<br/>use cases, services, ports"]
    domain["domain<br/>rules: scores, limits,<br/>waits, certificate"]

    presentation --> application
    infrastructure -->|"implements the ports"| application
    application --> domain
```

## Run it locally

You need Python 3.14, Node 24, pnpm, PostgreSQL 16 or later and Redis 7 or later.

### 1. Database and Redis

Start both and create an empty database named `attest`. With Docker:

```bash
docker run -d --name attest-postgres -e POSTGRES_PASSWORD=<password> -e POSTGRES_DB=attest -p 5432:5432 postgres:16
docker run -d --name attest-redis -p 6379:6379 redis:7
```

### 2. API

From `apps/api`:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install --require-hashes -r requirements-dev.txt
cp .env.example .env             # then fill DATABASE_URL
alembic upgrade head             # creates the tables
fastapi dev src/main.py          # http://127.0.0.1:8000, docs at /docs
```

### 3. Web

From `apps/web`, in another terminal:

```bash
pnpm install --frozen-lockfile
cp .env.example .env             # already points to the local API
pnpm dev                         # http://localhost:3000
```

Open http://localhost:3000 and create an account. Without an e-mail provider, the verification code is printed in the API's terminal. Starting an assessment needs a camera and the browser's permission to use it; `localhost` is allowed, and any other address needs HTTPS.

## Environment variables

Each app has its own `.env`, copied from its `.env.example`. Never commit it.

### API (`apps/api/.env`)

| Variable | Locally | In production | What it is for |
|---|---|---|---|
| `ENVIRONMENT` | **Required:** `dev` | `prod`, the default | `prod` refuses to start with a required key missing |
| `DATABASE_URL` | **Required** | **Required** | PostgreSQL, starting with `postgresql+asyncpg://` |
| `REDIS_URL` | **Required** | **Required** | Sessions, e-mail codes and limits. On Windows use `127.0.0.1`, not `localhost` |
| `COOKIE_SECURE` | **Required:** `false` | **Required:** `true` | Cookies only over HTTPS |
| `SECRET_KEY` | Optional | **Required,** 32+ characters | Signs sessions. Empty locally, every restart logs everyone out |
| `FRONTEND_ORIGINS` | Optional | **Required** | The web's address; the default is `http://localhost:3000` |
| `RESEND_API_KEY`, `EMAIL_FROM` | Optional | **Required** for login | Set both or neither. Without them, production answers 503 on every account route |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Optional | **One AI required** to grade | Without any AI, challenges and questions come from the catalog and no grade is given |
| `GROQ_API_KEY`, `GROQ_MODEL` | Optional | Same as above | With both, each is the other's fallback |
| `RAILWAY_SANDBOX_TOKEN`, `CODE_TRACKS_OPEN=true` | Optional | For two of the tracks | Without both, only Data Engineer opens |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Optional | Optional | Google login. Set both or neither |
| `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` | Optional | Optional | GitHub login. Set both or neither |
| `PUBLIC_WEB_URL` | With Google or GitHub | With Google or GitHub | The web's address, used in the login redirect |

The remaining keys (`AI_*`, `EXECUTION_*`, `CHALLENGE_MINUTES`, `ASSESSMENT_*`, calls per minute) are limits with a default; `.env.example` explains each one.

### Web (`apps/web/.env`)

| Variable | Locally | In production | What it is for |
|---|---|---|---|
| `API_URL` | **Required** | **Required** | The API's address, read only by the Next.js server |
| `PUBLIC_ORIGIN` | **Required** for certificates | **Required** for certificates | The web's public address, used in the certificate's link and QR Code |
| `REDIS_URL` | Optional | Optional | Cache of public reads |

## Tests

```bash
# apps/api
ruff check . && ruff format --check . && mypy src && lint-imports && pytest -q

# apps/web
pnpm check && pnpm test && pnpm test:ui
```

These need no database, Redis or AI key. The suites that use real PostgreSQL, Redis and Chrome are opt-in; [AGENTS.md](AGENTS.md) has their commands, and CI runs them on every pull request.

## Deploy

Pushing a version tag on a commit of `main` deploys to Railway: CI runs again, the API migrates the database and goes up, then the web. A push to `main` alone deploys nothing.

## Repository

| Path | What it holds |
|---|---|
| `apps/api` | FastAPI, migrations and tests |
| `apps/web` | Next.js app and BFF ([README](apps/web/README.md)) |
| [docs/PRD.md](docs/PRD.md) | Requirements, tasks and open decisions |
| [docs/adr](docs/adr/README.md) | Architecture decisions and the alternatives refused |
| [docs/assessment-api.md](docs/assessment-api.md) | Contract of the assessment routes |
| [docs/technical-debt.md](docs/technical-debt.md) | Known debt, in order of priority |
| [CONTEXT.md](CONTEXT.md) | Glossary |
| [AGENTS.md](AGENTS.md) | Rules and commands for contributors and coding agents |

## Known limits

- The browser's checks and telemetry can be bypassed or forged, and they cannot see another device. They guide the interview and never fail a candidate on their own.
- The code editor (Monaco) loads from a public CDN, so the challenge screen needs internet access.
- A valid certificate proves that its record was not changed. It is not yet signed by attest.ai (D-10 in the PRD).
- Account deletion and certificate removal are not built.
