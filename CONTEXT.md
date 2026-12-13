# attest.ai

Evidence-based technical certification: the candidate solves an unseen challenge, runs the solution in a controlled environment and defends their decisions in an AI-led interview; the recruiter checks the certificate on a public page.

This file is the shared vocabulary for docs, code, screens and conversations. Each entry picks one word per concept and lists the words to avoid. Rules and limits live in [docs/PRD.md](docs/PRD.md) (BR-NNN) and decisions in [docs/adr/](docs/adr/); entries point to them by id and never define a number here. When the code or the team's usage differs from an entry, fix the entry in the same change.

## Language

**Candidate**:
The person taking the assessment. Code: `candidate`. Their name is kept on the account (`accounts.name`, `CandidateNames`) and copied into each certificate at issue (`candidate_name`).
_Avoid_: user, student (there is no course).

**Recruiter**:
The person who opens the verification page to check a certificate. Has no account.
_Avoid_: company, client.

**Account**:
The candidate's login: a verified e-mail plus a password, a **Linked provider** or both (BR-011, BR-016). An account created through a provider has no password until the candidate sets one through password recovery (BR-013). Code: `account`, table `accounts`.
_Avoid_: user, profile, login (as a noun).

**Linked provider**:
Google or GitHub, once the candidate's account there is tied to their **Account** (BR-016, ADR 0007). The account keeps only that provider's id for the person: Google's `sub` or GitHub's numeric user id. A link never moves to another account. Code: `IdentityProvider`, columns `google_sub` and `github_id`.
_Avoid_: social account, identity, connection, OAuth account.

**Provider login attempt**:
The short-lived record of a Google or GitHub login between leaving for the provider and coming back: `state`, the PKCE verifier and the `nonce`, in a signed cookie (ADR 0007). Code: `OAuthAttempt`, cookie `attest_oauth`.
_Avoid_: OAuth session, login session (that is the **Login session**).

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
One pass of a candidate through one track, from challenge generation to certificate. Code: `assessment`, table `assessments`, `AssessmentRecord`, driven by `AssessmentLifecycle`, status `AssessmentStatus`; its id appears in the web route `assessment/[sessionId]`.
_Avoid_: session (clashes with a login session), attempt, exam, test.

**Challenge**:
The scenario written by the AI for an assessment, or filled from **Blueprints** when no AI can, split into **Parts**, each with its statement (BR-002). Code: `challenge`, `GeneratedChallenge`, stored in `AssessmentRow.challenge`.
_Avoid_: question, exercise, problem.

**Part**:
One step of a challenge's scenario, solved in any order: the candidate moves between parts freely until the **Submission** (BR-020). It holds a statement, the starter code the candidate edits, the visible tables or files and tests, and, kept on the server, the expected solution, the hidden checks and the **Prepared questions** (BR-002). Code: `ChallengePart`, `parts`.
_Avoid_: step, stage, task, section, exercise.

**Blueprint**:
The code of one kind of **Part**, written by the team, with gaps the server fills from the **Seed** (names, data), used when no AI can write the challenge (BR-002, ADR 0001). Comes with its expected solution, hidden checks and **Prepared questions**. Code: `Blueprint`, `blueprint_id`.
_Avoid_: template, question bank, mock.

**Prepared question**:
A question about one **Part**, written with it by the AI or by the team (**Blueprint**) and kept on the server, that the **Interview** asks only when no AI can write one (BR-002, BR-006). A **Blueprint**'s comes with the points a good answer covers (BR-018). Code: `prepared_questions`, `answer_points`. An interview turn records whether its question was the AI's or prepared; a prepared one cites no lines. Code: `QuestionSource`, `interview_turns.source`.
_Avoid_: question bank, quiz, follow-up.

**Seed**:
The value that generates the challenge; it draws the **Blueprints** of a filled one and fills their gaps.
_Avoid_: template.

**Draft**:
The code of one **Part** kept in the candidate's browser while the challenge time runs, so moving between parts or reloading keeps it; never graded and never sent before the **Submission**, cleared after it (BR-020). Code: `drafts`, `useDrafts`.
_Avoid_: autosave, cache, saved answer.

**Execution**:
Running the candidate's solution in the isolated environment and getting the test results (BR-003, BR-004, ADR 0002). Code: `SqlExecutor`, `SqlRun`.
_Avoid_: compile, run (as a noun).

**Submission**:
The final solution sent for grading, one code per **Part**, together with the telemetry; accepted until 30 seconds after the deadline. A part left blank or equal to its starter code is unanswered: none of its hidden tests passes and no question is asked about it, and a submission with no part answered ends the assessment as not passed with no interview. Otherwise it opens the interview. Code: `submission`, `PartSubmission.answered` (route `/challenge/submit`).
_Avoid_: delivery, answer (answers belong to the interview).

**Telemetry**:
Signals recorded by the browser during the challenge: pastes and the pasted snippets, tab switches and time spent (BR-005). Code: `telemetry`.
_Avoid_: anti-cheat, monitoring, proctoring (it steers questions, it does not punish).

**Interview**:
The sequence of Socratic questions about the decisions in the submitted code (BR-006). Code: `interview`, table `interview_turns`.
_Avoid_: chat, oral exam, defense.

**Question** / **Answer**:
One turn of the interview: the AI asks, the candidate answers.
_Avoid_: follow-up, message.

**Citation**:
The lines of the submitted code a question is about and a snippet that must sit on them, checked by the server before the question is shown (BR-006). Code: `CodeCitation`, checked by `check_question`.
_Avoid_: reference, quote (a quote is evidence for a score or a feedback entry).

**Hint**:
Help the candidate asks for during the challenge; it counts toward the Independence Score (see D-05 in the PRD). Code: `hint`.
_Avoid_: help, tip, clue.

**Report**:
The technical competence, reasoning and Independence Score of an assessment (BR-007). Code: `report`; its three scores are `ReportScores`.
_Avoid_: result (a result belongs to an execution), scorecard.

**Feedback**:
What the candidate did well, what went wrong, what to improve and what to study next, shown to them when an assessment ends (BR-015). Never contains the expected solution or the hidden tests. Code: `feedback`.
_Avoid_: correction, answer key, review (an answer key is exactly what it must not be).

**Evidence**:
What the server stored about an assessment and hands to the AI to question, grade and give feedback: the submitted code, the test counts, the telemetry and the interview turns. Every score and feedback entry quotes it, and a quote not found in the candidate's code or answers is refused (BR-007). Code: `EvaluationEvidence`.
_Avoid_: context, input, transcript (the transcript is only the turns).

**Answer key**:
Each **Part**'s expected solution and hidden datasets (BR-002). Never sent to the AI for the interview or the feedback, never in a response; the server runs it beside the candidate's solution to decide the tests (BR-004) and checks that AI output does not reveal it (BR-015). Code: `AnswerKey`, `expected_solution`, `hidden_datasets`, stored in `assessments.challenge_parts`.
_Avoid_: solution (alone), gabarito, expected output.

**Hidden dataset**:
Other rows for some of a **Part**'s tables, never shown to the candidate; the part's other tables keep their visible rows. Each hidden dataset is one hidden test, and so are the visible tables: a test passes when the candidate's query returns on that dataset what the expected solution returns (BR-004). Part of the **Answer key**. Code: `HiddenDataset`, `hidden_datasets`, `part_datasets`.
_Avoid_: hidden case, test case (alone), fixture, edge case (that is what a hidden dataset covers, not what it is).

**Step lease**:
The hold one request takes on an assessment before it runs the solution or waits on the AI, so two concurrent requests never execute or grade twice; the other is refused with `step_running` and retries. It expires on its own after 90 seconds. Code: `step_lease`, `acquire_step`, `StepConflict.STEP_RUNNING`.
_Avoid_: lock (it expires and is not exclusive for reads), mutex, claim.

**Abandon**:
The candidate ending an assessment in progress on their own; it counts as not passed (BR-014). Code: `abandon`, status `abandoned`.
_Avoid_: cancel, quit, give up.

**Waiting period**:
The days after a finished assessment, passed or not, before a new assessment on the same track opens, and the shorter one before the other tracks open after not passing (BR-014, D-11). Code: `ASSESSMENT_WAIT_DAYS`, `ASSESSMENT_OTHER_TRACKS_WAIT_DAYS`, error `ASSESSMENT_WAITING_PERIOD`.
_Avoid_: cooldown, lockout, ban.

**Challenge time**:
The time the candidate has to work on the challenge, counted by the server from when the challenge is shown (BR-017). The countdown on the screen only displays it. Code: `deadline`, `challenge_time`.
_Avoid_: timer (that is the one on the screen), timeout, session time.

**Independence Score**:
The candidate's autonomy score, computed by the server (BR-007; how it combines its inputs is open, D-03). Code: `independence_score`.
_Avoid_: autonomy score, cheat score.

**Certificate**:
The immutable record issued at the end of a passed assessment (BR-008). Code: `certificate`; stored as `StoredCertificate` (canonical record, certificate hash and salt).
_Avoid_: diploma, badge, seal. "Seal" never names the certificate; in the code, `seal` is only the operation that computes a certificate hash (see Certificate hash).

**Certificate hash**:
The certificate's public id, used in the link and the QR Code (ADR 0004). Sealing a canonical record computes it; verification recomputes it. Code: `certificate_hash`; the operations `CertificateHasher.seal` and `CertificateHasher.matches`; on the web, `certificateId` (`isCertificateId`, `CertificateQrCode`).
_Avoid_: code, token, key.

**Canonical record**:
The fixed, versioned set of certificate fields the certificate hash covers: the three public facts on the verification page (the candidate's name copied from the account at issue, track and issue time), the three scores (kept in the record and hash, shown only on the candidate's private report, BR-009) and internal fields never shown (assessment id and format version). The salt is hashed with it but is not part of it (ADR 0004). Code: `CertificateRecord`.
_Avoid_: payload, body, certificate data.

**Verification page**:
The public page where the recruiter checks a certificate (BR-009). Web route `verify/[certificateId]`. Behind it, `CertificateVerification` answers valid (with the public summary), invalid or not found; valid means the stored record matches the certificate hash, not who issued it (D-10).
_Avoid_: validation page, lookup.

**BFF**:
The Next server between the browser and FastAPI: tRPC procedures and the `/api/v1` proxy, forwarding session cookies (ADR 0005). It owns no auth rule. Code: `apps/web/src/server/`.
_Avoid_: gateway, middleware, backend (that is FastAPI).

**Public read cache**:
The Redis cache of FastAPI answers that are the same for every visitor, kept by the BFF (ADR 0005). Code: `getPublic`.
_Avoid_: Next cache, CDN cache.

**Circuit**:
Per AI provider, open after repeated availability failures; while open the provider is skipped at once. After the cool-down, a background **Probe** makes a trial call and closes it on success (ADR 0001). Code: `CircuitStore`, `AiCircuitProbe`; Redis keys `ai_circuit_open`, `ai_circuit_cooldown`.
_Avoid_: breaker (alone), health check, fuse.

**AI operation**:
Everything one AI answer costs, under one deadline and one cap on outbound requests: each request, retry and wait, the fallback to the other provider and each new request after invalid output (ADR 0001, BR-007). A call made inside an operation joins it and never resets its limits. When the block that started it ends, the operation is closed and refuses every request, even from a task that outlives the block; work that is not part of the answer, such as a background job, starts an independent operation of its own. Code: `ai_operation`, `independent_ai_operation`, `AiOperation` (`closed`).
_Avoid_: AI call (one operation can make several), session, request budget (the cap is one of its two limits, and the per-minute provider budget is another limit, shared by all operations).

## Relationships

- A **Candidate** has one **Account**, which has many **Login sessions**.
- An **Account** has at most one Google and one GitHub **Linked provider**; each provider account is linked to one **Account**.
- An **Assessment** belongs to one **Candidate** and one **Track**, and has one **Challenge**.
- A **Challenge** has the **Parts** its **Track** sets; each **Part** has its **Prepared questions**.
- An **Assessment** has many **Executions**, one **Submission**, one **Interview** with 1 to 3 **Questions** (none when no **Part** was answered), one **Report** and at most one **Certificate**.
- A **Certificate** is found by its **Certificate hash** on the **Verification page**.

## Flagged ambiguities

- `sessionId` (web route `assessment/[sessionId]`) is the assessment's id. The API calls it `assessment_id`, with the challenge inside the assessment and no id of its own; the web still has to rename it to `assessmentId`.
- `certificateId` (web route `verify/[certificateId]`) and `{hash}` (API `GET /certificate/{hash}`) are the same value. Recommendation: call it `certificateHash` on both sides.
- The original description uses "attempt" as a synonym for **Assessment**; use **Assessment**.
