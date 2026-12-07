---
status: proposed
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
