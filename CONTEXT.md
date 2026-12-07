# attest.ai

Evidence-based technical certification: the candidate solves an unseen challenge, runs the solution in a controlled environment and defends their decisions in an AI-led interview; the recruiter checks the certificate on a public page.

This file is the shared vocabulary for docs, code, screens and conversations. Each entry picks one word per concept and lists the words to avoid. Rules and limits live in [docs/PRD.md](docs/PRD.md) (BR-NNN) and decisions in [docs/adr/](docs/adr/); entries point to them by id and never define a number here. When the code or the team's usage differs from an entry, fix the entry in the same change.

## Language

**Candidate**:
The person taking the assessment. Code: `candidate`.
_Avoid_: user, student (there is no account and no course).

**Recruiter**:
The person who opens the verification page to check a certificate. Has no account.
_Avoid_: company, client.

**Track**:
The area assessed: Data Engineer, AI Engineer or Full Stack Engineer (BR-001). Code: `track`.
_Avoid_: course, area, stack, module.

**Assessment**:
One pass of a candidate through one track, from challenge generation to certificate. Code: `assessment`; its id appears in the web route `assessment/[sessionId]`.
_Avoid_: session (clashes with a login session), attempt, exam, test.

**Challenge**:
The statement and dataset/schema generated for an assessment from a seed (BR-002). Code: `challenge`, id `challenge_id`.
_Avoid_: question, exercise, problem.

**Seed**:
The value that generates the challenge and lets it be reproduced for audit.
_Avoid_: template.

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

**Hint**:
Help the candidate asks for during the challenge; it counts toward the Independence Score (see D-05 in the PRD). Code: `hint`.
_Avoid_: help, tip, clue.

**Report**:
The technical competence, reasoning and Independence Score of an assessment (BR-007). Code: `report`.
_Avoid_: result (a result belongs to an execution), scorecard.

**Independence Score**:
The candidate's autonomy score, computed by the server (BR-007, formula in D-03). Code: `independence_score`.
_Avoid_: autonomy score, cheat score.

**Certificate**:
The immutable record issued at the end of a passed assessment (BR-008). Code: `certificate`.
_Avoid_: diploma, badge, seal.

**Certificate hash**:
The certificate's public id, used in the link and the QR Code (ADR 0004). Code: `certificate_hash`.
_Avoid_: code, token, key.

**Verification page**:
The public page where the recruiter checks a certificate (BR-009). Web route `verify/[certificateId]`.
_Avoid_: validation page, lookup.

## Relationships

- An **Assessment** belongs to one **Candidate** and one **Track**, and has one **Challenge**.
- An **Assessment** has many **Executions**, one **Submission**, one **Interview** with 2 to 3 **Questions**, one **Report** and at most one **Certificate**.
- A **Certificate** is found by its **Certificate hash** on the **Verification page**.

## Flagged ambiguities

- `sessionId` (web route `assessment/[sessionId]`) and `challenge_id` (API) look like the same assessment id under two names. Recommendation: one id, `assessmentId` on the web and `assessment_id` in the API, with the challenge inside the assessment.
- `certificateId` (web route `verify/[certificateId]`) and `{hash}` (API `GET /certificate/{hash}`) are the same value. Recommendation: call it `certificateHash` on both sides.
- The original description uses "attempt" as a synonym for **Assessment**; use **Assessment**.
