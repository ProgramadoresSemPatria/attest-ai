"""Settings for the assessment: AI providers (ADR 0001), executor limits (ADR 0002) and the timing rules
of BR-006, BR-014 and BR-016."""

import pytest

from tests.conftest import make_settings
from tests.test_health import PROD

GEMINI = {"gemini_api_key": "g-key", "gemini_model": "gemini-model-id"}
GROQ = {"groq_api_key": "q-key", "groq_model": "groq-model-id"}
PROD_WITHOUT_AI = {k: v for k, v in PROD.items() if not k.startswith(("gemini_", "groq_"))}


def test_prod_refuses_to_boot_without_an_ai_provider() -> None:
    # ADR 0001 amendment: with neither provider, prod does not boot.
    with pytest.raises(ValueError, match="GEMINI_API_KEY and GEMINI_MODEL, or GROQ_API_KEY and GROQ_MODEL"):
        make_settings(**PROD_WITHOUT_AI)


@pytest.mark.parametrize("providers", [GEMINI, GROQ, {**GEMINI, **GROQ}], ids=["gemini", "groq", "both"])
def test_prod_boots_with_one_or_both_ai_providers(providers: dict[str, str]) -> None:
    settings = make_settings(**PROD_WITHOUT_AI, **providers)
    assert settings.gemini_configured == ("gemini_model" in providers)
    assert settings.groq_configured == ("groq_model" in providers)


def test_outside_prod_no_ai_provider_is_allowed() -> None:
    settings = make_settings()
    assert not settings.gemini_configured
    assert not settings.groq_configured


@pytest.mark.parametrize(
    ("half", "missing"),
    [
        ({"gemini_api_key": "g-key"}, "GEMINI_MODEL"),
        ({"gemini_model": "gemini-model-id"}, "GEMINI_API_KEY"),
        ({"groq_api_key": "q-key"}, "GROQ_MODEL"),
        ({"groq_model": "groq-model-id"}, "GROQ_API_KEY"),
    ],
)
def test_a_provider_needs_both_key_and_model(half: dict[str, str], missing: str) -> None:
    # Half a provider would look configured and fail on the first call; refuse it in any environment.
    with pytest.raises(ValueError, match=missing):
        make_settings(**half)


def test_timing_defaults_follow_the_requirements() -> None:
    settings = make_settings()
    assert settings.challenge_minutes == 60  # BR-016
    assert settings.challenge_grace_seconds == 30  # BR-016
    assert settings.break_seconds == 180  # BR-006
    assert settings.resume_window_minutes == 30  # BR-006
    assert settings.retake_wait_days == 30  # BR-014, D-11


def test_the_wait_can_be_zero_for_the_demo() -> None:
    # D-11: the demo environment uses 0 to show the flow twice.
    assert make_settings(retake_wait_days=0).retake_wait_days == 0


@pytest.mark.parametrize(
    "field",
    [
        "challenge_minutes",
        "resume_window_minutes",
        "execution_timeout_seconds",
        "execution_memory_mb",
        "execution_max_rows",
        "execution_max_concurrent",
    ],
)
def test_limits_must_be_positive(field: str) -> None:
    with pytest.raises(ValueError, match=field):
        make_settings(**{field: 0})


@pytest.mark.parametrize("field", ["challenge_grace_seconds", "break_seconds", "retake_wait_days"])
def test_waits_cannot_be_negative(field: str) -> None:
    with pytest.raises(ValueError, match=field):
        make_settings(**{field: -1})
