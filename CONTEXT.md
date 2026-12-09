# attest.ai

Evidence-based technical certification: the candidate solves an unseen challenge, runs the solution in a controlled environment and defends their decisions in an AI-led interview; the recruiter checks the certificate on a public page.

This file is the shared vocabulary for docs, code, screens and conversations. Each entry picks one word per concept and lists the words to avoid. Rules and limits live in [docs/PRD.md](docs/PRD.md) (BR-NNN) and decisions in [docs/adr/](docs/adr/); entries point to them by id and never define a number here. When the code or the team's usage differs from an entry, fix the entry in the same change.

## Language

**Candidate**:
The person taking the assessment. Code: `candidate`.
_Avoid_: user, student (there is no course).

**Recruiter**:
The person who opens the verification page to check a certificate. Has no account.
_Avoid_: company, client.

**Account**:
The candidate's login: e-mail, password and a verified e-mail (BR-011). Code: `account`, table `accounts`.
_Avoid_: user, profile, login (as a noun).

**Login session**:
What keeps a candidate logged in after login: an **Access token** plus a **Refresh token**, both in HttpOnly cookies (BR-012, ADR 0006). It starts at login and keeps its start time through refreshes; a password reset ends every session that started before it (BR-013). Code: `session` in the auth layer only; route `GET /api/v1/auth/session`.
_Avoid_: using "session" for an **Assessment**; "me" for the session route.

**Access token**:
The signed, 60-minute credential sent on every request and checked against the account without Redis. Code: `access_token`, `AccessTokens`, cookie `attest_access`.
_Avoid_: session token, bearer token.

**Refresh token**:
The opaque, 7-day, single-use credential that renews the access token; its hash lives in Redis. A **Token family** is the chain of refresh tokens of one login: reusing a spent one ends the family. Code: `refresh_token`, `RefreshTokenStore`, `family`, cookie `attest_refresh`.
_Avoid_: renewal token, remember-me token.

**Verification code** / **Reset code**:
The 6-digit, single-use codes sent by e-mail to confirm the e-mail (BR-011) or set a new password (BR-013). Code: purposes `verify_email` and `reset_password`.
_Avoid_: token, OTP, PIN.

**Track**:
The area assessed: Data Engineer, AI Engineer or Full Stack Engineer (BR-001). Code: `track`.
_Avoid_: course, area, stack, module.

**Assessment**:
One pass of a candidate through one track, from challenge generation to certificate. Code: `assessment`; its id appears in the web route `assessment/[sessionId]`.
_Avoid_: session (clashes with a login session), attempt, exam, test.

**Challenge**:
The scenario, tables and data generated for an assessment, made of **Parts** (BR-002). Stored whole; grading always uses the stored one. Code: `challenge`, id `challenge_id`.
_Avoid_: question, exercise, problem.

**Part**:
One task of a challenge, answered by one query, with its own **Visible tests** and **Hidden tests** (BR-002). Code: `part`.
_Avoid_: question (that is the interview), step, item.

**Visible test** / **Hidden test**:
A check of a part's query against an expected result computed by the server: on the data the candidate sees, or on other data with the same tables and the part's edge cases, which the candidate never sees (BR-004). Executions report only visible tests.
_Avoid_: test case, sample, answer key.

**Seed**:
The value the challenge is generated from, kept with the stored challenge for audit. It does not reproduce the challenge: an AI does not return the same output from the same seed.
_Avoid_: template.

**Execution**:
Running the candidate's query in the isolated environment, before submitting (only the visible data, BR-017) or when grading (BR-004). Code: `execution`, route `/challenge/execute`.
_Avoid_: compile, run (as a noun).

**Submission**:
The final solution sent for grading, together with the telemetry; when the **Challenge time** ends without one, the last **Draft** becomes the submission. Opens the **Break** and then the interview. Code: `submission` (route `/challenge/submit`).
_Avoid_: delivery, answer (answers belong to the interview).

**Challenge time**:
The time the candidate has to work on the challenge, counted by the server from when the challenge is shown (BR-016). The countdown on the screen only displays it. Code: `deadline`.
_Avoid_: timer, duration, exam time.

**Draft**:
The candidate's code saved on the server while the **Challenge time** runs (BR-016). Code: `draft`.
_Avoid_: autosave (that is the mechanism), backup, snapshot.

**Break**:
The rest of up to a few minutes between the **Submission** and the interview, while the server grades and prepares the first question (BR-006). Code: `break_ends_at`.
_Avoid_: pause, rest, intermission.

**Resume window**:
How long an interview waits for a candidate who stopped answering before it ends as not passed (BR-006). A dropped connection resumes inside it; it does not run while the AI is down.
_Avoid_: timeout, grace period (that is the 30 seconds after the **Challenge time**).

**Telemetry**:
Signals recorded by the browser during the challenge: pastes and the pasted snippets, tab switches and time spent (BR-005). Code: `telemetry`.
_Avoid_: anti-cheat, monitoring, proctoring (it steers questions, it does not punish).

**Interview**:
The sequence of Socratic questions about the decisions in the submitted code (BR-006). Code: `interview`.
_Avoid_: chat, oral exam, defense.

**Question** / **Answer**:
One turn of the interview: the AI asks, the candidate answers.
_Avoid_: follow-up, message.

**Hint**:
Help the candidate asks for during the challenge; it counts toward the Independence Score (see D-05 in the PRD). Code: `hint`.
_Avoid_: help, tip, clue.

**Report**:
The technical competence, reasoning and Independence Score of an assessment (BR-007). Code: `report`.
_Avoid_: result (a result belongs to an execution), scorecard.

**Feedback**:
What the candidate did well, what went wrong, what to improve and what to study next, shown to them when an assessment ends (BR-015). Never contains the expected solution or the hidden tests. Code: `feedback`.
_Avoid_: correction, answer key, review (an answer key is exactly what it must not be).

**Abandon**:
The candidate ending an assessment in progress on their own; it counts as not passed (BR-014). Code: `abandon`, status `abandoned`.
_Avoid_: cancel, quit, give up.

**Waiting period**:
The days after a finished assessment, passed or not, before a new assessment on the same track opens (BR-014, D-11). Code: `waiting_period`.
_Avoid_: cooldown, lockout, ban.

**Independence Score**:
The candidate's autonomy score, computed by the server (BR-007, formula in D-03). Code: `independence_score`.
_Avoid_: autonomy score, cheat score.

**Certificate**:
The immutable record issued at the end of a passed assessment (BR-008). Code: `certificate`.
_Avoid_: diploma, badge, seal.

**Certificate hash**:
The certificate's public id, used in the link and the QR Code (ADR 0004). Code: `certificate_hash`.
_Avoid_: code, token, key.

**Canonical record**:
The fixed, versioned set of certificate fields the certificate hash covers: the public facts on the verification page (the candidate's name copied from the account at issue, track, issue time and the three scores) and internal fields never shown (assessment id and format version). The salt is hashed with it but is not part of it (ADR 0004). Code: `CertificateRecord`.
_Avoid_: payload, body, certificate data.

**Verification page**:
The public page where the recruiter checks a certificate (BR-009). Web route `verify/[certificateId]`.
_Avoid_: validation page, lookup.

**BFF**:
The Next server between the browser and FastAPI: tRPC procedures and the `/api/v1` proxy, forwarding session cookies (ADR 0005). It owns no auth rule. Code: `apps/web/src/server/`.
_Avoid_: gateway, middleware, backend (that is FastAPI).

**Public read cache**:
The Redis cache of FastAPI answers that are the same for every visitor, kept by the BFF (ADR 0005). Code: `getPublic`.
_Avoid_: Next cache, CDN cache.

## Relationships

- A **Candidate** has one **Account**, which has many **Login sessions**.
- An **Assessment** belongs to one **Candidate** and one **Track**, and has one **Challenge**.
- A **Challenge** has 2 **Parts**; each **Part** has **Visible tests** and **Hidden tests**.
- An **Assessment** has one **Challenge time**, a **Draft** that each save replaces, many **Executions**, one **Submission**, one **Interview** with 2 to 3 **Questions**, one **Report** and at most one **Certificate**.
- A **Certificate** is found by its **Certificate hash** on the **Verification page**.

## Flagged ambiguities

- `sessionId` (web route `assessment/[sessionId]`) and `challenge_id` (API) look like the same assessment id under two names. Recommendation: one id, `assessmentId` on the web and `assessment_id` in the API, with the challenge inside the assessment.
- `certificateId` (web route `verify/[certificateId]`) and `{hash}` (API `GET /certificate/{hash}`) are the same value. Recommendation: call it `certificateHash` on both sides.
- The original description uses "attempt" as a synonym for **Assessment**; use **Assessment**.
