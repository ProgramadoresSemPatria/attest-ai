# Product

<!-- impeccable:product-schema 1 -->

Design-facing product record for Impeccable. Requirements, limits and decisions live in `docs/PRD.md` (BR-NNN, D-NN) and the vocabulary in `CONTEXT.md`; when this file and the PRD disagree, the PRD wins and this file is fixed.

## Platform

web

## Users

- **Candidate (primary):** a data, AI or full stack engineer who wants proof of competence that a recruiter can trust. They use the product alone, without a guide: create an account, verify the e-mail, pick one track, solve an unseen challenge in the browser, defend their decisions in a short AI interview, and get a report and a certificate. Screens must work for someone who has never heard of attest.ai; the 2026-12-16 pitch is a consequence of a usable flow, not the target.
- **Recruiter:** opens a certificate link or QR Code, without an account, to confirm it is authentic and what it states.

No admin in the PoC.

## Product Purpose

Recruiters cannot tell someone who understands the solution they delivered from someone who reproduced code or used an AI assistant without understanding it. attest.ai certifies with evidence: a challenge generated per assessment, code executed and graded on the server, and a Socratic interview about the candidate's own decisions. Success for the PoC: a Data Engineer candidate completes the whole flow (challenge, execution, interview, report, certificate) on their own, and a recruiter validates the certificate through its QR Code.

## Positioning

The certificate attests understanding, not attendance or a fixed-answer score: every challenge is new, the server decides every result, and the candidate must explain their own code. AI assistants are not allowed during the assessment; documentation and web search are (BR-005). What is measured is whether the candidate solved it and understands what they delivered (Independence Score). Telemetry steers questions and never punishes on its own.

## Operating Context

- Candidate flow: sign-up with e-mail code, login, password recovery by e-mail code, track picker, challenge with a code editor (Monaco) and executions, submission, interview of 2 to 3 questions, report with 3 scores (technical competence, reasoning, Independence Score), certificate.
- Recruiter flow: public verification page reached by link or QR Code, showing only name, track, date, the 3 scores and validity.
- Account screens are the first ones to be built (Step 1b in the PRD).

## Capabilities and Constraints

- Language: pt-BR for every screen now; i18n comes later. Certificate translation is a separate open decision (D-08).
- Stack (existing): Next.js 16, React 19, Tailwind CSS 4, shadcn/ui on Base UI primitives (`base-nova`), TanStack Query; the browser calls a BFF (tRPC and `/api/v1` proxy), never FastAPI directly.
- Auth rules the screens must respect (BR-011 to BR-013): answers never reveal whether an e-mail has an account; 6-digit e-mail codes (verification valid 15 minutes, reset 10 minutes, locked after 5 wrong tries); password of 8+ characters with upper, lower, digit and special character, at most 72 bytes; rate limits answer 429 ("too many attempts, please wait"); auth may answer 503 when the session store or the e-mail provider is unavailable.
- Only Data Engineer (SQL) is enabled in the PoC; AI Engineer and Full Stack stay off until the sandbox exists (D-01).
- Personal data is limited to name and e-mail (LGPD). The public page never shows code, telemetry or the interview.
- Use the CONTEXT.md words in copy: candidate, assessment, track, challenge, execution, submission, interview, report, certificate, Independence Score, verification code / reset code. Avoid "user", "exam", "test" (for the assessment), "OTP", "token" (for codes), "anti-cheat", "proctoring".
- Open: e-mail provider (D-07), hosting (D-04), score formula and minimum score (D-03).

## Brand Commitments

- Name written `attest.ai`, lowercase. No logo, colors or fonts are defined yet.

## Evidence on Hand

- No customers, testimonials, metrics, partner logos or press exist. Do not invent any, nor numbers of certified candidates.
- No logo or brand assets in the repository (`apps/web/public` holds only the create-next-app placeholders).

## Product Principles

1. **Evidence over claims:** every screen shows what was checked and by whom (the server); nothing suggests a score or result the server did not compute.
2. **Fair, never punitive:** the no-AI-assistant rule is stated plainly before the challenge, and telemetry is framed as context for the interview, never as surveillance; a suspicion alone never fails anyone.
3. **Usable alone:** a candidate who has never seen the product completes each step without help; errors say what to do next.
4. **Fail closed, say so plainly:** when something is down, the screen says the action did not happen and when to try again; it never pretends success.
5. **Privacy by default:** ask for and show only name and e-mail; account answers never reveal whether someone else has an account.

## Accessibility & Inclusion

No product-specific standard was set. Undecided; WCAG 2.2 AA is the working assumption until the team confirms it.
