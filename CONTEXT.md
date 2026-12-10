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
The area assessed: Data Engineer, AI Engineer or Full Stack Engineer (BR-001). Code: `track`; the enum `Track`, whose values are part of the canonical record and never change while its format exists (ADR 0004).
_Avoid_: course, area, stack, module.

**Assessment**:
One pass of a candidate through one track, from challenge generation to certificate. Code: `assessment`; its id appears in the web route `assessment/[sessionId]`.
_Avoid_: session (clashes with a login session), attempt, exam, test.

**Challenge**:
What the candidate solves in an assessment: its **Parts**, built by the server from **Blueprints** and a **Seed** (BR-002). Stored whole; grading always uses the stored one. Code: `challenge`, id `challenge_id`.
_Avoid_: question, exercise, problem, exam.

**Part**:
One task of a challenge, answered by one query (Data Engineer) or one code change (Full Stack), with its own **Visible tests** and **Hidden tests** and its weight in the technical score (BR-004, BR-007). Parts grow in difficulty. Code: `part`.
_Avoid_: question (that is the interview), level, step, item.

**Blueprint**:
The code of one kind of **Part**, written and versioned by the team, with gaps the server fills from the seed (domain, names, data, the variant of the defect, edge-case limits), plus its expected solution, its hidden tests and its **Prepared questions** (BR-002, ADR 0007). The same seed and the same Blueprint version always fill the same part. Code: `blueprint`.
_Avoid_: template, pattern, bank item, question.

**Seed**:
The value the server fills the Blueprints from. With the Blueprint versions, it reproduces the challenge exactly, for audit and for a scripted demo.
_Avoid_: template.

**Visible test** / **Hidden test**:
A check of a part's solution run by the server: one the candidate sees and can run before submitting, or one they never see, which decides the part's result (BR-004). Code: `visible_tests`, `hidden_tests`.
_Avoid_: test case, sample, answer key.

**Hotfix**:
The last Full Stack part: a production incident to fix fast, such as a route that crashes or answers 503 on a large payload, or one too slow for its input (BR-018). Code: `hotfix`.
_Avoid_: performance part, bonus, optimization.

**Execution**:
Running the candidate's solution in the isolated environment and getting the test results (BR-003, BR-004). Code: `execution`.
_Avoid_: compile, run (as a noun).

**Submission**:
The final solution sent for grading, together with the telemetry. Opens the interview. Code: `submission` (route `/challenge/submit`).
_Avoid_: delivery, answer (answers belong to the interview).

**Telemetry**:
Signals recorded by the browser during the challenge: pastes and the pasted snippets, tab switches and time spent (BR-005). Code: `telemetry`.
_Avoid_: anti-cheat, monitoring, proctoring (it steers questions, it does not punish).

**Interview**:
The sequence of Socratic questions about the decisions in the submitted code (BR-006). Code: `interview`.
_Avoid_: chat, oral exam, defense.

**Question** / **Answer**:
One turn of the interview: the AI asks, the candidate answers.
_Avoid_: follow-up, message.

**Opening question**:
The fixed first question of every interview: how hard the challenge was and what the candidate did. Asked without an AI; its answer is graded for coherence with the submitted code (BR-006). Code: `opening_question`.
_Avoid_: warm-up, survey, icebreaker.

**Prepared question**:
A question written in a Blueprint about its own defect, asked when both AI providers fail (BR-006). Code: `prepared_questions`.
_Avoid_: generic question, fallback question, default question.

**Awaiting grade**:
The state of an assessment whose interview ended and whose report does not exist yet: the AI has not graded it, or its quota is spent (BR-019). Neither passed nor not passed. Code: status `awaiting_grade`.
_Avoid_: pending (also used for an interview waiting for the candidate), processing, under review.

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
The N days after an assessment that did not pass before a new assessment on the same track opens (BR-014, D-11). Code: `waiting_period`.
_Avoid_: cooldown, lockout, ban.

**Independence Score**:
The candidate's autonomy score, computed by the server (BR-007, formula in D-03). Code: `independence_score`.
_Avoid_: autonomy score, cheat score.

**Certificate**:
The immutable record issued at the end of a passed assessment (BR-008). Code: `certificate`.
_Avoid_: diploma, badge, seal. "Seal" never names the certificate; in the code, `seal` is only the operation that computes a certificate hash (see Certificate hash).

**Certificate hash**:
The certificate's public id, used in the link and the QR Code (ADR 0004). Sealing a canonical record computes it; verification recomputes it. Code: `certificate_hash`; the operations `CertificateHasher.seal` and `CertificateHasher.matches`.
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
- A **Challenge** has 2 (Data Engineer) or 3 (Full Stack) **Parts**; each **Part** is filled from one **Blueprint** and the challenge's **Seed**.
- An **Assessment** has many **Executions**, one **Submission**, one **Interview** with an **Opening question** and 2 to 3 **Questions**, one **Report** and at most one **Certificate**.
- A **Certificate** is found by its **Certificate hash** on the **Verification page**.

## Flagged ambiguities

- `sessionId` (web route `assessment/[sessionId]`) and `challenge_id` (API) look like the same assessment id under two names. Recommendation: one id, `assessmentId` on the web and `assessment_id` in the API, with the challenge inside the assessment.
- `certificateId` (web route `verify/[certificateId]`) and `{hash}` (API `GET /certificate/{hash}`) are the same value. Recommendation: call it `certificateHash` on both sides.
- The original description uses "attempt" as a synonym for **Assessment**; use **Assessment**.
