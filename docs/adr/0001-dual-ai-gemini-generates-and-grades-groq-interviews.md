---
status: accepted
date: 2026-12-07
type: software
---

# ADR 0001: Dual-AI: Gemini generates and grades, Groq runs the interview with Gemini as fallback

## Context

The PoC uses AI at two points with opposite needs:

- **Challenge generation and grading** (BR-002, BR-007): needs reliable structured output (dataset, schema, scores) and tolerates a few seconds of latency.
- **Interview** (BR-006): the candidate waits for the next question in real time; high latency breaks the conversation.

The obvious option, one provider for everything, forces a choice between structured-output quality and conversational latency. A single provider with a free or unstable quota also takes the whole assessment down when it fails.

## Decision

- Gemini Flash (Google AI Studio) generates the challenge from the seed and produces the structured grading, validated by a Pydantic schema.
- Groq (Llama 3.3) asks the interview questions. When Groq fails or times out after its retries, the same question is requested from Gemini.
- Both clients live in `apps/api/src/infrastructure/ai/`, behind a port in `application/ports/`; model ids and keys come from configuration (`config.py`, environment variables).

## Alternatives

- **Gemini for everything.** One integration. Switch when Gemini's interview latency is acceptable in tests with candidates; the cost is configuration only, because the port already exists.

## Rejected alternatives

- **One provider without fallback.** Simpler, but any outage or quota limit leaves the candidate stuck mid-interview with no certificate.
- **Local model (Ollama).** No per-call cost or quota, but needs a GPU or a larger server, and latency on a regular server is worse than Groq's.

## Consequences

- Two API keys, two clients and two sets of rate limits to watch.
- Gemini is a single point of failure for generation and grading: if it is down, there is no new challenge and no report. It fails loudly and closed: the assessment stays pending and no certificate is issued (BR-006).
- Questions from the fallback may differ in style; grading does not depend on which model asked.
- Providers retire models; since ids live in configuration, a swap is one environment variable, but it must be noticed (an unknown-model error shows in the logs).

## Amendment (2026-12-08: Gemini, Groq or both, by configuration)

Accepted by the team, with this change: the PoC must run with whichever provider has a key and quota, so the pair is no longer required.

- A provider is on when its key and model id are set in configuration (`apps/api/src/config.py`; neither exists yet). A deployment runs with Gemini only, Groq only, or both.
- **One provider:** it generates the challenge, grades and runs the interview. There is no fallback.
- **Both:** the split in the Decision above holds (Gemini generates and grades, Groq interviews), and each one is the other's fallback, now also for generation and grading.
- **None:** the API refuses to boot in prod, like the other required settings.
- Prompts and output schemas do not depend on the provider: every answer passes the same Pydantic schema before use (BR-007), whichever model wrote it.
- This reverses the rejection of "One provider without fallback" above: it is allowed as a configuration, with the cost below.

### Rejected in this amendment

- **Requiring both providers.** Keeps the fallback always on, but blocks every demo until two accounts with quota exist, and one missing key stops the whole flow.
- **A model router (one API in front of many models).** One key and many fallbacks, but a new vendor, and candidate code and answers would pass through one more third party.

### Consequences of the amendment

- With one provider, it is a single point of failure for everything: an outage or a spent quota leaves the assessment pending and issues no certificate (fail closed, BR-006). Loud: the AI calls fail in the logs.
- Groq only means Llama also generates the challenge and the grading as structured output, which this ADR first gave to Gemini for reliability. Check it against the schemas with the real model before the demo; invalid output is discarded and requested again, so it fails slow, not wrong.
- Tests mock the AI port and must cover the three configurations: Gemini only, Groq only, both with the fallback.

## Amendment (2026-12-09: challenges come from Blueprints, grading waits for the quota)

The free tiers turned out tighter than this ADR assumed, and a challenge written whole by a model is uneven in difficulty. Three changes:

- **No AI builds the challenge.** The server fills it from Blueprints (ADR 0007, BR-002). Gemini no longer generates challenges; the AI is used for the interview questions, the grading and the feedback only.
- **Grading happens after the assessment.** When the interview ends, the assessment is awaiting grade; a background job asks the AI and tries again later when the providers fail or the quota is spent (BR-019). This replaces "the assessment stays pending" in the Consequences above for grading: the candidate is not asked to come back, they get an e-mail.
- **The interview no longer stops when both providers fail.** The opening question needs no AI, and when both providers fail the next question comes from the Blueprints' prepared questions (BR-006). The answers are graded later, like the rest.

### Rejected in this amendment

- **A paid tier to keep real-time grading.** Removes the queue, but the project runs on free tiers only (Constraints in docs/PRD.md).
- **Generic fallback questions for every track.** No Blueprint work needed, but they cite nothing from the candidate's code, which BR-006 requires.

### Consequences of the amendment

- A candidate may wait hours for a result on a day the quota runs out. It fails closed: no certificate and no "not passed" until a validated grade exists.
- Prepared questions are fixed per Blueprint, so a candidate who drew the same Blueprint before may have seen them; they are used only when both providers fail.
