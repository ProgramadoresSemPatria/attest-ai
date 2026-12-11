"""Structured grading of a finished assessment (BR-007).

The AI only proposes scores. The proposal is `GradingProposal`, parsed strictly by the shared AI port's
`complete_structured`. `accept_grading` then checks what a schema cannot (the interview is finished, each
score cites the candidate's own code or answers) and only then returns `ReportScores`. Nothing here retries,
falls back or calls a provider: that is the platform's. Nothing here weighs the scores or decides a pass:
that is D-03.
"""

from typing import Annotated

from pydantic import Field

from src.application.dto.evaluation import EvaluationEvidence, ModelPrompt
from src.application.services.evaluation_content import (
    CANDIDATE_CONTENT_RULE,
    Quotes,
    StrictSchema,
    base_server_facts,
    candidate_document,
    grounding_sources,
    require_finished_interview,
    require_grounded,
)
from src.domain.policies.certificate_record import SCORE_MAX, SCORE_MIN
from src.domain.value_objects.report_scores import ReportScores

Score = Annotated[int, Field(ge=SCORE_MIN, le=SCORE_MAX)]


class ScoreJudgement(StrictSchema):
    score: Score
    evidence: Quotes


class GradingProposal(StrictSchema):
    technical: ScoreJudgement
    reasoning: ScoreJudgement
    independence: ScoreJudgement


GRADING_SYSTEM_PROMPT = f"""You grade one finished technical assessment of attest.ai.

{CANDIDATE_CONTENT_RULE}

Score three dimensions, each an integer from 0 to 100:
- technical: correctness and quality of the submitted code, using the hidden test counts in `server_facts`.
- reasoning: how well the interview answers explain and justify concrete decisions in the submitted code.
- independence: whether the candidate solved and defended the work on their own, from the hints used, \
the number of executions, the telemetry and the quality of the defense. Telemetry can be forged and a paste \
may come from allowed documentation or web search: never treat telemetry alone as proof of AI assistance.

For each dimension give 1 to 5 `evidence` quotes copied verbatim from `candidate_content.submitted_code` \
or from an interview `answer`, that justify the score. Do not quote the questions, the telemetry or the \
server facts.

Reply with JSON only, exactly in this shape and with no other field:
{{"technical": {{"score": 0, "evidence": ["..."]}}, "reasoning": {{"score": 0, "evidence": ["..."]}}, \
"independence": {{"score": 0, "evidence": ["..."]}}}}"""


def grading_prompt(evidence: EvaluationEvidence) -> ModelPrompt:
    require_finished_interview(evidence)
    return ModelPrompt(
        system=GRADING_SYSTEM_PROMPT, user=candidate_document(evidence, base_server_facts(evidence))
    )


def accept_grading(proposal: GradingProposal, evidence: EvaluationEvidence) -> ReportScores:
    """The authoritative scores, or `EvaluationRejected`: never a substituted or clamped score."""
    require_finished_interview(evidence)
    sources = grounding_sources(evidence)
    for part, judgement in (
        ("technical", proposal.technical),
        ("reasoning", proposal.reasoning),
        ("independence", proposal.independence),
    ):
        require_grounded(f"grading.{part}", judgement.evidence, sources)
    return ReportScores(
        technical_score=proposal.technical.score,
        reasoning_score=proposal.reasoning.score,
        independence_score=proposal.independence.score,
    )
