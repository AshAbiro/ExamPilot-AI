"""Retry with exponential backoff and jitter, plus timeout normalisation."""

from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from ai_engine.errors import AIErrorCode, AIProviderError


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    max_attempts: int = 3
    base_delay_seconds: float = 0.5
    max_delay_seconds: float = 8.0
    jitter_ratio: float = 0.2  # +/- 20 %

    def __post_init__(self) -> None:
        if not 1 <= self.max_attempts <= 10:
            raise ValueError("max_attempts must be between 1 and 10")
        if self.base_delay_seconds < 0 or self.max_delay_seconds < self.base_delay_seconds:
            raise ValueError("invalid delays")
        if not 0 <= self.jitter_ratio <= 1:
            raise ValueError("jitter_ratio must be in [0, 1]")

    def delay(self, attempt: int, rand: Callable[[], float] = random.random) -> float:
        """Delay after the given failed 1-based attempt."""
        base = min(self.max_delay_seconds, self.base_delay_seconds * (2 ** (attempt - 1)))
        jitter = base * self.jitter_ratio * (2 * rand() - 1)
        return max(0.0, base + jitter)


async def with_timeout[T](awaitable: Awaitable[T], seconds: float, provider: str) -> T:
    try:
        return await asyncio.wait_for(awaitable, timeout=seconds)
    except TimeoutError as exc:
        raise AIProviderError(
            AIErrorCode.TIMEOUT, f"provider did not respond within {seconds}s", provider=provider
        ) from exc


async def call_with_retries[T](
    operation: Callable[[], Awaitable[T]],
    policy: RetryPolicy,
    *,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    rand: Callable[[], float] = random.random,
) -> T:
    """Run ``operation``; retry only errors marked retryable. Honours Retry-After hints."""
    attempt = 1
    while True:
        try:
            return await operation()
        except AIProviderError as exc:
            if not exc.retryable or attempt >= policy.max_attempts:
                raise
            delay = policy.delay(attempt, rand)
            if exc.retry_after_seconds is not None:
                delay = min(policy.max_delay_seconds, max(delay, exc.retry_after_seconds))
            await sleep(delay)
            attempt += 1
