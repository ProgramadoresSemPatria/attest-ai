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

- A provider is on when its key and model id are set in configuration (`apps/api/src/config.py`). A deployment runs with Gemini only, Groq only, or both.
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

## Amendment (2026-12-09: circuit breaker and rate limit per provider)

Retries alone make every call pay the whole cycle during an outage: up to three timed-out attempts on one provider, then three on the other, before the interview falls back. The candidate waits for nothing and the quota is spent on a provider that is down.

- **A circuit breaker per provider** opens after a number of consecutive availability failures (timeout, 5xx, 429) and skips that provider at once while open. After a cool-down, a background probe makes one trial call per interval and closes the circuit on success; a failed trial keeps it open for another cool-down. The open state also expires after a longer safety limit, so a circuit never stays open forever if the probe stops running. Its state lives in Redis, so every API instance sees the same circuit, and only one instance runs the probe per interval (a lock in Redis). All numbers are set in configuration.
- **A rate limit on the AI:** a cap of calls per assessment, and a per-minute budget per provider below its free tier. Going over counts as unavailable, like an open circuit.
- **An output that fails its schema or the question check (BR-006) is not an availability failure** and never opens the circuit: it is requested again within the retries above.
- **Both providers unavailable:** a new challenge is filled from a Blueprint instead of generated; until Blueprints exist, generation refuses (fail closed). The interview asks a prepared question at once (BR-006): the AI writes the prepared questions together with the challenge, in the same validated output, so each one is about that challenge's code and costs no extra call; a challenge filled from a Blueprint takes the Blueprint's. Grading waits and tries again later. Nothing passes or is certified meanwhile.
- **Redis unavailable:** the circuit state cannot be read, so the provider counts as unavailable (fail closed): the interview uses a prepared question and grading waits.
- One guard wraps the AI model port, so callers do not change. It checks the circuit, then reads the cap, then spends the budget and then the cap: a call refused by one limit never spends the other, and an assessment at its cap never takes the shared budget from other candidates. It reuses the attempt counter the auth limits already use (`apps/api/src/infrastructure/redis/attempt_counter.py`).

### Rejected in this amendment

- **A breaker in process memory.** No Redis call and simpler, but each instance learns about an outage on its own and forgets it on restart, so several instances keep paying the timeouts.
- **Retries only, no breaker.** Nothing new to build, but every interview turn during an outage waits for every timeout before it falls back.
- **A bank of generic prepared questions per track.** Simpler, with nothing to validate per challenge, but its questions cannot cite the candidate's code, so the interview loses its value exactly when the AI is down.
- **Closing the circuit when the cool-down expires, with no probe.** No background job, but the first calls after the cool-down are real candidate calls used as trials, and after a long outage the failure count has expired too, so every instance pays the timeouts again until the threshold reopens it.

### Consequences of the amendment

- A short provider hiccup can open the circuit and send a few candidates prepared questions that a retry would have avoided; the cool-down bounds it, and the recorded question source shows it.
- Redis becomes a dependency of every AI call; its outage degrades the interview to prepared questions instead of failing it.
- The API runs a background job: with several instances only one probes per interval, and the probe's trial calls count toward the provider's per-minute budget.

## Amendment (2026-12-12: Blueprints are the fallback, for the challenge and the interview)

The amendment above named Blueprints as what fills a challenge with both providers unavailable, without saying how. An unmerged proposal went further: every challenge from Blueprints, no AI. The product owner settled it: the AI is the default, Blueprints are plan B.

- **When a Blueprint is used:** no provider gave a valid challenge within one time limit shared by both providers, every retry and every wait, or the challenge it gave failed the check before it is shown (BR-002). The limit is 20 seconds, set in configuration. The retries above alone add up to about 96 seconds, longer than a candidate or the web waits.
- **How it is drawn:** each part has its own catalog, and each part is drawn on its own (BR-002), so 3 Blueprints for each of 2 parts give 9 combinations, each with new names and data.
- **In the interview:** with both providers down, the next question is a prepared one (BR-006), from the AI's challenge or from the Blueprint.
- **Grading has no fallback.** It waits as pending and is tried again when the candidate opens the result (BR-018). The team writes, with each Blueprint question, the points a good answer covers, so the AI grades it against the same points later.

### Rejected in this amendment

- **Blueprints for every challenge, no AI.** No wait, no quota and even difficulty, but the variety is only what the team writes: with a few Blueprints per part, candidates soon share the same structure. It becomes the better choice if real generation proves too slow or too uneven.
- **Grading free text without an AI** (keywords, or a fixed score for a prepared question). Results would never wait, but a pasted or memorised answer would score as well as an understood one.
- **Whole ready-made challenges, drawn one at a time.** Simpler to write, but 3 of them are 3 challenges, where 3 Blueprints per part are 9.

### Consequences of the amendment

- The team writes and maintains Blueprints, an estimated 2 to 4 hours each with tests. Until every part of a track has one, generation still refuses when the AI is down.
- A candidate with a Blueprint and one with an AI challenge may face different difficulty. Quiet: only comparing the scores of the two groups shows it, so the stored challenge says where it came from.
- If real generation usually takes longer than the limit, almost every challenge becomes a Blueprint. Also quiet, and not measured yet: time it with the real model before settling the limit.
