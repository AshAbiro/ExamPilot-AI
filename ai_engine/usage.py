"""Usage tracking and cost estimation interfaces.

Prices are configuration, never hard-coded: provider pricing changes and a stale
number would be a fabricated cost. With no configured price, cost is ``None``
(unknown) rather than zero.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Protocol

from ai_engine.providers.base import Capability, Usage

_MILLION = Decimal(1_000_000)


@dataclass(frozen=True, slots=True)
class ModelPrice:
    """USD prices for one provider/model. Any component may be None (not billed / unknown)."""

    input_per_million_tokens: Decimal | None = None
    output_per_million_tokens: Decimal | None = None
    per_audio_minute: Decimal | None = None
    per_million_characters: Decimal | None = None


@dataclass(frozen=True, slots=True)
class UsageRecord:
    provider: str
    model: str
    capability: Capability
    usage: Usage
    latency_ms: float
    succeeded: bool
    estimated_cost_usd: Decimal | None
    error_code: str | None = None
    occurred_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class UsageTracker(Protocol):
    def record(self, record: UsageRecord) -> None: ...


class CostEstimator:
    def __init__(self, prices: Mapping[tuple[str, str], ModelPrice] | None = None) -> None:
        self._prices = dict(prices or {})

    def estimate(self, provider: str, model: str, usage: Usage) -> Decimal | None:
        price = self._prices.get((provider, model))
        if price is None:
            return None
        total = Decimal(0)
        components = (
            (price.input_per_million_tokens, Decimal(usage.input_tokens) / _MILLION),
            (price.output_per_million_tokens, Decimal(usage.output_tokens) / _MILLION),
            (price.per_audio_minute, Decimal(str(usage.audio_seconds)) / Decimal(60)),
            (price.per_million_characters, Decimal(usage.characters) / _MILLION),
        )
        for unit_price, quantity in components:
            if quantity and unit_price is None:
                return None  # billed dimension with unknown price: cost is unknown
            if unit_price is not None:
                total += unit_price * quantity
        return total


class InMemoryUsageTracker:
    def __init__(self) -> None:
        self.records: list[UsageRecord] = []

    def record(self, record: UsageRecord) -> None:
        self.records.append(record)

    def total_cost(self) -> Decimal | None:
        """Sum of known costs; None if any successful call had an unknown cost."""
        total = Decimal(0)
        for r in self.records:
            if r.succeeded and r.estimated_cost_usd is None:
                return None
            total += r.estimated_cost_usd or Decimal(0)
        return total
