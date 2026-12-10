"""AIGateway: the single entry point the backend uses for AI calls.

Responsibilities: provider selection, timeout, retry, response validation,
usage tracking and cost estimation. Individual adapters only translate requests.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import cast

from pydantic import BaseModel

from ai_engine.errors import AIProviderError
from ai_engine.providers.base import (
    AIProvider,
    Capability,
    Embedder,
    EmbeddingRequest,
    EmbeddingResult,
    PronunciationAssessmentRequest,
    PronunciationAssessmentResult,
    PronunciationAssessor,
    SpeechToText,
    SpeechToTextRequest,
    SpeechToTextResult,
    StructuredGenerator,
    StructuredOutputRequest,
    StructuredOutputResult,
    TextGenerationRequest,
    TextGenerationResult,
    TextGenerator,
    TextToSpeech,
    TextToSpeechRequest,
    TextToSpeechResult,
    Usage,
)
from ai_engine.registry import ProviderRegistry
from ai_engine.retry import RetryPolicy, call_with_retries, with_timeout
from ai_engine.usage import CostEstimator, InMemoryUsageTracker, UsageRecord, UsageTracker
from ai_engine.validation import parse_structured


class _HasModelUsage:
    model: str
    usage: Usage


class AIGateway:
    def __init__(
        self,
        registry: ProviderRegistry,
        *,
        timeout_seconds: float = 30.0,
        retry: RetryPolicy | None = None,
        tracker: UsageTracker | None = None,
        cost: CostEstimator | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self._registry = registry
        self._timeout = timeout_seconds
        self._retry = retry or RetryPolicy()
        self._tracker = tracker or InMemoryUsageTracker()
        self._cost = cost or CostEstimator()
        self._sleep = sleep

    async def _run[R](
        self,
        capability: Capability,
        preferred: str | None,
        invoke: Callable[[AIProvider], Awaitable[R]],
    ) -> R:
        provider = self._registry.select(capability, preferred)
        started = time.perf_counter()
        try:
            result = await call_with_retries(
                lambda: with_timeout(invoke(provider), self._timeout, provider.name),
                self._retry,
                sleep=self._sleep,
            )
        except AIProviderError as exc:
            self._track(
                provider.name,
                "unknown",
                capability,
                usage=Usage(),
                started=started,
                error_code=exc.code.value,
            )
            raise
        described = cast(_HasModelUsage, result)
        self._track(
            provider.name,
            described.model,
            capability,
            usage=described.usage,
            started=started,
            error_code=None,
        )
        return result

    def _track(
        self,
        provider: str,
        model: str,
        capability: Capability,
        *,
        usage: Usage,
        started: float,
        error_code: str | None,
    ) -> None:
        self._tracker.record(
            UsageRecord(
                provider=provider,
                model=model,
                capability=capability,
                usage=usage,
                latency_ms=round((time.perf_counter() - started) * 1000, 2),
                succeeded=error_code is None,
                estimated_cost_usd=self._cost.estimate(provider, model, usage),
                error_code=error_code,
            )
        )

    async def generate_text(
        self, request: TextGenerationRequest, *, provider: str | None = None
    ) -> TextGenerationResult:
        return await self._run(
            Capability.TEXT_GENERATION,
            provider,
            lambda p: cast(TextGenerator, p).generate_text(request),
        )

    async def generate_structured[T: BaseModel](
        self, request: StructuredOutputRequest[T], *, provider: str | None = None
    ) -> StructuredOutputResult[T]:
        async def invoke(p: AIProvider) -> StructuredOutputResult[T]:
            raw, model, usage = await cast(StructuredGenerator, p).generate_raw_structured(request)
            value = parse_structured(raw, request.schema, provider=p.name)
            return StructuredOutputResult(
                value=value, raw_text=raw, provider=p.name, model=model, usage=usage
            )

        return await self._run(Capability.STRUCTURED_OUTPUT, provider, invoke)

    async def transcribe(
        self, request: SpeechToTextRequest, *, provider: str | None = None
    ) -> SpeechToTextResult:
        return await self._run(
            Capability.SPEECH_TO_TEXT, provider, lambda p: cast(SpeechToText, p).transcribe(request)
        )

    async def synthesize(
        self, request: TextToSpeechRequest, *, provider: str | None = None
    ) -> TextToSpeechResult:
        return await self._run(
            Capability.TEXT_TO_SPEECH, provider, lambda p: cast(TextToSpeech, p).synthesize(request)
        )

    async def embed(
        self, request: EmbeddingRequest, *, provider: str | None = None
    ) -> EmbeddingResult:
        return await self._run(
            Capability.EMBEDDINGS, provider, lambda p: cast(Embedder, p).embed(request)
        )

    async def assess_pronunciation(
        self, request: PronunciationAssessmentRequest, *, provider: str | None = None
    ) -> PronunciationAssessmentResult:
        return await self._run(
            Capability.PRONUNCIATION_ASSESSMENT,
            provider,
            lambda p: cast(PronunciationAssessor, p).assess_pronunciation(request),
        )
