"""Structured AI grading of a finished interview (BR-007, BR-018).

The AI proposes only the reasoning and Independence scores: technical competence comes from the hidden tests
the server ran, never from the AI. The proposal is `GradingProposal`, parsed strictly by the AI platform.
`accept_grading` then checks what a schema cannot (the interview is finished, each score cites the
candidate's own code or answers) and only then returns `AiScores`. Nothing here retries, falls back or calls
a provider: that is the platform's. Nothing here weighs the scores or decides a pass: that is `grade()`.
"""

from dataclasses import dataclass
from typing import Annotated

from pydantic import Field

from src.application.dto.evaluation import EvaluationEvidence, ModelPrompt
from src.application.services.evaluation_content import (
    CANDIDATE_CONTENT_RULE,
    Json,
    Quotes,
    StrictSchema,
    base_server_facts,
    candidate_document,
    grounding_sources,
    require_finished_interview,
    require_grounded,
)
from src.domain.policies.certificate_record import SCORE_MAX, SCORE_MIN

Score = Annotated[int, Field(ge=SCORE_MIN, le=SCORE_MAX)]


class ScoreJudgement(StrictSchema):
    score: Score
    evidence: Quotes


class GradingProposal(StrictSchema):
    reasoning: ScoreJudgement
    independence: ScoreJudgement


@dataclass(frozen=True, slots=True, kw_only=True)
class AiScores:
    """The two scores the AI may propose, accepted: whole numbers from 0 to 100 (BR-007)."""

    reasoning: int
    independence: int


GRADING_SYSTEM_PROMPT = f"""You grade one finished technical assessment of attest.ai.

{CANDIDATE_CONTENT_RULE}

Score two dimensions, each an integer from 0 to 100. Technical correctness is measured by the server's \
hidden tests, whose counts are in `server_facts` for context only: do not score it.
- reasoning: how well the interview answers explain and justify concrete decisions in the submitted code. \
When `server_facts.good_answer_points` lists a question, its `points` are what the team expects a good \
answer to cover: judge that answer by how many it covers and how well, in the candidate's own words; a \
correct point that is not listed counts too.
- independence: whether the candidate solved and defended the work on their own, from the hints used, \
the number of executions, the telemetry and the quality of the defense. Telemetry can be forged and a paste \
may come from the documentation opened inside the assessment: never treat telemetry alone as proof of AI \
assistance.

For each dimension give 1 to 5 `evidence` quotes copied verbatim from `candidate_content.submitted_code` \
or from an interview `answer`, that justify the score. Do not quote the questions, the telemetry or the \
server facts.

Reply with JSON only, exactly in this shape and with no other field:
{{"reasoning": {{"score": 0, "evidence": ["..."]}}, "independence": {{"score": 0, "evidence": ["..."]}}}}"""


def grading_prompt(evidence: EvaluationEvidence) -> ModelPrompt:
    require_finished_interview(evidence)
    facts = base_server_facts(evidence)
    points: list[Json] = [
        {"question": turn.question, "points": list(turn.answer_points)}
        for turn in evidence.turns
        if turn.answer_points
    ]
    if points:
        facts["good_answer_points"] = points
    return ModelPrompt(system=GRADING_SYSTEM_PROMPT, user=candidate_document(evidence, facts))


def accept_grading(proposal: GradingProposal, evidence: EvaluationEvidence) -> AiScores:
    """The two accepted scores, or `EvaluationRejected`: never a substituted or clamped score."""
    require_finished_interview(evidence)
    sources = grounding_sources(evidence)
    for part, judgement in (("reasoning", proposal.reasoning), ("independence", proposal.independence)):
        require_grounded(f"grading.{part}", judgement.evidence, sources)
    return AiScores(reasoning=proposal.reasoning.score, independence=proposal.independence.score)
