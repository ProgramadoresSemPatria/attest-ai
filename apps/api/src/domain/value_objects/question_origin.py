from enum import StrEnum


class QuestionOrigin(StrEnum):
    """Where an interview question came from (BR-006). Recorded with each question for the grading and to tune
    the prompts: a share of prepared questions above the outage rate means the AI output keeps failing."""

    AI = "ai"
    AI_REPAIRED = "ai_repaired"  # asked again with the reason the first output failed the check
    AI_CLEAN = "ai_clean"  # asked again without the candidate's answers, which may hold a prompt injection
    PREPARED = "prepared"  # a Blueprint's prepared question: no AI provider was available
