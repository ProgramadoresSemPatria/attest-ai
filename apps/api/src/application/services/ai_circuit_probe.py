import logging
from collections.abc import Mapping

from src.application.ports.ai import AiUnavailable, TextModel
from src.application.ports.ai_resilience import CircuitStore
from src.application.ports.auth import AttemptCounter
from src.application.services.ai_resilience import (
    BUDGET_WINDOW_SECONDS,
    AiLimits,
    budget_key,
    failures_key,
)
from src.domain.exceptions.errors import AppError, ErrorCode

# Fixed trial prompts: no candidate content ever goes into a probe, and its output is not used.
PROBE_SYSTEM = "Reply with the single word ok."
PROBE_USER = "ok"

logger = logging.getLogger(__name__)


class AiCircuitProbe:
    """Decides when an open circuit closes: one trial call per provider whose cool-down is over (ADR 0001).

    It calls the models directly, not through the guard, which refuses every call while the circuit is
    open; the trial still spends the provider's per-minute budget. When the store is down it stops and
    leaves every circuit as it is (fail closed).
    """

    def __init__(
        self,
        *,
        models: Mapping[str, TextModel],
        circuit: CircuitStore,
        counter: AttemptCounter,
        limits_by_provider: Mapping[str, AiLimits],
    ) -> None:
        missing = [provider for provider in models if provider not in limits_by_provider]
        if missing:
            raise ValueError(f"AI limits missing for providers: {', '.join(missing)}")
        self._models = models
        self._circuit = circuit
        self._counter = counter
        self._limits = limits_by_provider

    async def run(self) -> None:
        for provider, model in self._models.items():
            try:
                await self._probe(provider, model)
            except AppError as err:
                if err.code is not ErrorCode.SERVICE_UNAVAILABLE:
                    raise
                logger.warning("AI probe store unavailable, circuits unchanged: provider=%s", provider)
                return

    async def _probe(self, provider: str, model: TextModel) -> None:
        if not await self._circuit.due_for_trial(provider):
            return
        limits = self._limits[provider]
        if (
            await self._counter.increment(budget_key(provider), BUDGET_WINDOW_SECONDS)
            > limits.calls_per_minute
        ):
            logger.info("AI probe skipped, per-minute budget spent: provider=%s", provider)
            return
        try:
            await model.complete(PROBE_SYSTEM, PROBE_USER)
        except AiUnavailable:
            await self._circuit.open(
                provider,
                cooldown_seconds=limits.cooldown_seconds,
                max_open_seconds=limits.max_open_seconds,
            )
            logger.warning("AI probe failed, circuit stays open: provider=%s", provider)
            return
        except AppError:
            raise
        except Exception as err:
            logger.warning(
                "AI probe error, circuit unchanged: provider=%s error=%s", provider, type(err).__name__
            )
            return
        await self._circuit.close(provider)
        await self._counter.reset(failures_key(provider))
        logger.info("AI circuit closed by probe: provider=%s", provider)
