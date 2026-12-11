import logging
from collections.abc import Mapping
from dataclasses import dataclass

from src.application.ports.ai import AiRefused, AiUnavailable, ModelsFor, TextModel
from src.application.ports.ai_resilience import AiRateLimited, CircuitStore
from src.application.ports.auth import AttemptCounter
from src.domain.exceptions.errors import AppError, ErrorCode

# Seconds the per-assessment call count lives: longer than any assessment, so the cap holds for all of it.
ASSESSMENT_WINDOW_SECONDS = 24 * 60 * 60
# Seconds of the per-provider budget window: the budget is a number of calls per minute.
BUDGET_WINDOW_SECONDS = 60
# The failure count lives this many cool-downs from the first failure. A success, or the probe closing the
# circuit, resets it sooner. It does not outlive the safety limit: a circuit closed by that limit, never
# by the probe, starts again from zero and reopens only at the threshold.
FAILURE_WINDOW_COOLDOWNS = 3

logger = logging.getLogger(__name__)


def budget_key(provider: str) -> str:
    """The attempt-counter key of a provider's per-minute budget."""
    return f"ai_budget:{provider}"


def assessment_key(assessment_id: str) -> str:
    """The attempt-counter key of an assessment's AI calls, both providers together."""
    return f"ai_calls:{assessment_id}"


def failures_key(provider: str) -> str:
    """The attempt-counter key of a provider's availability failures."""
    return f"ai_failures:{provider}"


@dataclass(frozen=True, slots=True)
class AiLimits:
    failure_threshold: int
    cooldown_seconds: int
    max_open_seconds: int
    calls_per_minute: int
    calls_per_assessment: int


def _store_down(err: AppError) -> bool:
    return err.code is ErrorCode.SERVICE_UNAVAILABLE


class GuardedModel:
    def __init__(
        self,
        *,
        model: TextModel,
        provider: str,
        counter: AttemptCounter,
        circuit: CircuitStore,
        limits: AiLimits,
        assessment_id: str | None = None,
    ) -> None:
        self._model = model
        self._provider = provider
        self._counter = counter
        self._circuit = circuit
        self._limits = limits
        self._assessment_id = assessment_id

    async def complete(self, system: str, user: str) -> str:
        try:
            await self._admit()
        except AppError as err:
            if not _store_down(err):
                raise
            logger.warning("AI guard store unavailable before call: provider=%s", self._provider)
            raise AiRefused(self._provider) from err

        try:
            text = await self._model.complete(system, user)
        except AiRefused:
            raise  # the provider rejected the request itself: not an availability failure
        except AiUnavailable:
            await self._record_failure()
            raise

        try:
            await self._counter.reset(self._failures_key)
        except AppError as err:
            if not _store_down(err):
                raise
            logger.warning("AI guard store unavailable after success: provider=%s", self._provider)
        return text

    @property
    def _failures_key(self) -> str:
        return failures_key(self._provider)

    async def _admit(self) -> None:
        if await self._circuit.is_open(self._provider):
            raise AiRefused(self._provider)
        cap_key = assessment_key(self._assessment_id) if self._assessment_id is not None else None
        if cap_key is not None and await self._counter.count(cap_key) >= self._limits.calls_per_assessment:
            raise AiRateLimited(self._provider)
        calls = await self._counter.increment(budget_key(self._provider), BUDGET_WINDOW_SECONDS)
        if calls > self._limits.calls_per_minute:
            raise AiRateLimited(self._provider)
        if cap_key is not None:
            # Shared by both providers on purpose: the cap is on the assessment, not on one provider.
            calls = await self._counter.increment(cap_key, ASSESSMENT_WINDOW_SECONDS)
            if calls > self._limits.calls_per_assessment:
                raise AiRateLimited(self._provider)

    async def _record_failure(self) -> None:
        """Count an availability failure and open the circuit at the threshold; never raises a store error."""
        try:
            failures = await self._counter.increment(
                self._failures_key, FAILURE_WINDOW_COOLDOWNS * self._limits.cooldown_seconds
            )
            if failures >= self._limits.failure_threshold:
                await self._circuit.open(
                    self._provider,
                    cooldown_seconds=self._limits.cooldown_seconds,
                    max_open_seconds=self._limits.max_open_seconds,
                )
                logger.warning("AI circuit opened: provider=%s", self._provider)
        except AppError as err:
            if not _store_down(err):
                raise
            logger.warning("AI guard store unavailable after failure: provider=%s", self._provider)


def guard(
    model: TextModel,
    *,
    provider: str,
    counter: AttemptCounter,
    circuit: CircuitStore,
    limits: AiLimits,
    assessment_id: str | None = None,
) -> TextModel:
    return GuardedModel(
        model=model,
        provider=provider,
        counter=counter,
        circuit=circuit,
        limits=limits,
        assessment_id=assessment_id,
    )


def guarded_in_order(
    models: Mapping[str, TextModel],
    *,
    counter: AttemptCounter,
    circuit: CircuitStore,
    limits_by_provider: Mapping[str, AiLimits],
) -> ModelsFor:
    """The providers' models, each behind its guard, in the mapping's order (the ADR 0001 fallback order).

    A guard per call: cheap, and it carries the assessment whose cap the calls count toward.
    """
    missing = [provider for provider in models if provider not in limits_by_provider]
    if missing:
        raise ValueError(f"AI limits missing for providers: {', '.join(missing)}")

    def for_assessment(assessment_id: str | None) -> list[TextModel]:
        return [
            guard(
                model,
                provider=provider,
                counter=counter,
                circuit=circuit,
                limits=limits_by_provider[provider],
                assessment_id=assessment_id,
            )
            for provider, model in models.items()
        ]

    return for_assessment
