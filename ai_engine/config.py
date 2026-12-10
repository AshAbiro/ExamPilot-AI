"""Build an AIGateway from configuration."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from ai_engine.gateway import AIGateway
from ai_engine.providers.mock import DeterministicMockProvider
from ai_engine.registry import ProviderRegistry
from ai_engine.retry import RetryPolicy
from ai_engine.usage import CostEstimator, UsageTracker

ProviderName = Literal["none", "mock"]  # real providers are added in later phases


@dataclass(frozen=True, slots=True)
class AIEngineConfig:
    provider: ProviderName = "none"
    timeout_seconds: float = 30.0
    retry: RetryPolicy = field(default_factory=RetryPolicy)
    is_production: bool = False

    def __post_init__(self) -> None:
        if self.provider == "mock" and self.is_production:
            raise ValueError("the mock AI provider is for automated tests only")


def build_gateway(
    config: AIEngineConfig,
    *,
    tracker: UsageTracker | None = None,
    cost: CostEstimator | None = None,
) -> AIGateway:
    """With provider="none" the gateway is built but every call fails with
    PROVIDER_NOT_CONFIGURED — features must show "unavailable", never fake output."""
    registry = ProviderRegistry()
    if config.provider == "mock":
        registry.register(DeterministicMockProvider())
    return AIGateway(
        registry,
        timeout_seconds=config.timeout_seconds,
        retry=config.retry,
        tracker=tracker,
        cost=cost,
    )
