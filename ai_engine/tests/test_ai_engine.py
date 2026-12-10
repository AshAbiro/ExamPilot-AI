"""AI engine: mock determinism, gateway retries/timeouts, validation, usage and cost."""

from __future__ import annotations

import asyncio
from decimal import Decimal

import pytest
from pydantic import BaseModel

from ai_engine.config import AIEngineConfig, build_gateway
from ai_engine.errors import AIErrorCode, AIProviderError, code_for_http_status
from ai_engine.gateway import AIGateway
from ai_engine.providers.base import (
    Capability,
    EmbeddingRequest,
    PronunciationAssessmentRequest,
    SpeechToTextRequest,
    StructuredOutputRequest,
    TextGenerationRequest,
    TextGenerationResult,
    TextToSpeechRequest,
    Usage,
)
from ai_engine.providers.mock import DeterministicMockProvider
from ai_engine.registry import ProviderRegistry, detect_capabilities
from ai_engine.retry import RetryPolicy, call_with_retries
from ai_engine.usage import CostEstimator, InMemoryUsageTracker, ModelPrice
from ai_engine.validation import parse_structured


class BandFeedback(BaseModel):
    summary: str
    criteria: list[str]


async def _no_sleep(_seconds: float) -> None:
    return None


def _gateway(
    provider: DeterministicMockProvider, **kwargs: object
) -> tuple[AIGateway, InMemoryUsageTracker]:
    registry = ProviderRegistry()
    registry.register(provider)
    tracker = InMemoryUsageTracker()
    gateway = AIGateway(registry, tracker=tracker, sleep=_no_sleep, **kwargs)  # pyright: ignore[reportArgumentType]
    return gateway, tracker


def test_mock_is_deterministic() -> None:
    request = TextGenerationRequest(prompt="Explain the present perfect tense.")
    first = asyncio.run(DeterministicMockProvider().generate_text(request))
    second = asyncio.run(DeterministicMockProvider().generate_text(request))
    other = asyncio.run(
        DeterministicMockProvider().generate_text(TextGenerationRequest(prompt="x"))
    )
    assert first == second
    assert first.text != other.text
    assert first.text.startswith("[mock response ")


def test_mock_declares_and_implements_every_capability() -> None:
    assert detect_capabilities(DeterministicMockProvider()) == frozenset(Capability)


def test_all_capabilities_through_gateway() -> None:
    fixtures = {"BandFeedback": {"summary": "Clear", "criteria": ["coherence"]}}
    gateway, tracker = _gateway(DeterministicMockProvider(structured_fixtures=fixtures))

    async def run() -> None:
        structured = await gateway.generate_structured(
            StructuredOutputRequest(prompt="assess", schema=BandFeedback)
        )
        assert structured.value == BandFeedback(summary="Clear", criteria=["coherence"])
        stt = await gateway.transcribe(
            SpeechToTextRequest(audio=b"\x00" * 64, mime_type="audio/wav")
        )
        assert stt.transcript.startswith("mock transcript")
        tts = await gateway.synthesize(TextToSpeechRequest(text="Hello", language="en"))
        assert tts.audio.startswith(b"MOCK-AUDIO:")
        emb = await gateway.embed(EmbeddingRequest(texts=["a", "b"]))
        assert emb.dimensions == 8
        assert len(emb.vectors) == 2
        assert abs(sum(x * x for x in emb.vectors[0]) - 1.0) < 1e-9
        pron = await gateway.assess_pronunciation(
            PronunciationAssessmentRequest(audio=b"\x01" * 64, reference_text="thirty")
        )
        assert 0.0 <= pron.overall <= 1.0

    asyncio.run(run())
    assert len(tracker.records) == 5
    assert all(r.succeeded for r in tracker.records)


def test_retryable_errors_are_retried() -> None:
    provider = DeterministicMockProvider(
        failures=[AIErrorCode.RATE_LIMITED, AIErrorCode.UNAVAILABLE]
    )
    gateway, tracker = _gateway(provider, retry=RetryPolicy(max_attempts=3))
    result = asyncio.run(gateway.generate_text(TextGenerationRequest(prompt="hi")))
    assert isinstance(result, TextGenerationResult)
    assert provider.calls == 3
    assert tracker.records[-1].succeeded


def test_non_retryable_errors_fail_fast() -> None:
    provider = DeterministicMockProvider(failures=[AIErrorCode.AUTHENTICATION])
    gateway, tracker = _gateway(provider, retry=RetryPolicy(max_attempts=5))
    with pytest.raises(AIProviderError) as excinfo:
        asyncio.run(gateway.generate_text(TextGenerationRequest(prompt="hi")))
    assert excinfo.value.code is AIErrorCode.AUTHENTICATION
    assert provider.calls == 1
    assert tracker.records[-1].succeeded is False
    assert tracker.records[-1].error_code == "authentication"


def test_retries_give_up_after_max_attempts() -> None:
    provider = DeterministicMockProvider(failures=[AIErrorCode.TIMEOUT] * 5)
    gateway, _ = _gateway(provider, retry=RetryPolicy(max_attempts=2))
    with pytest.raises(AIProviderError):
        asyncio.run(gateway.generate_text(TextGenerationRequest(prompt="hi")))
    assert provider.calls == 2


def test_timeout_is_normalised() -> None:
    class SlowProvider(DeterministicMockProvider):
        async def generate_text(self, request: TextGenerationRequest) -> TextGenerationResult:
            await asyncio.sleep(1)
            return await super().generate_text(request)

    registry = ProviderRegistry()
    registry.register(SlowProvider())
    gateway = AIGateway(registry, timeout_seconds=0.01, retry=RetryPolicy(max_attempts=1))
    with pytest.raises(AIProviderError) as excinfo:
        asyncio.run(gateway.generate_text(TextGenerationRequest(prompt="hi")))
    assert excinfo.value.code is AIErrorCode.TIMEOUT


def test_retry_after_hint_is_honoured() -> None:
    delays: list[float] = []

    async def record_sleep(seconds: float) -> None:
        delays.append(seconds)

    attempts = {"n": 0}

    async def flaky() -> str:
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise AIProviderError(AIErrorCode.RATE_LIMITED, "slow down", retry_after_seconds=5)
        return "ok"

    policy = RetryPolicy(max_attempts=2, base_delay_seconds=0.1, max_delay_seconds=8)
    assert asyncio.run(call_with_retries(flaky, policy, sleep=record_sleep)) == "ok"
    assert delays == [5]


def test_backoff_grows_and_is_capped() -> None:
    policy = RetryPolicy(base_delay_seconds=1, max_delay_seconds=4, jitter_ratio=0)
    assert [policy.delay(n) for n in (1, 2, 3, 4)] == [1, 2, 4, 4]


@pytest.mark.parametrize(
    "raw",
    ["not json", '{"summary": 1}', '{"summary": "x"}', "[1, 2]"],
)
def test_invalid_structured_output_rejected(raw: str) -> None:
    with pytest.raises(AIProviderError) as excinfo:
        parse_structured(raw, BandFeedback, provider="t")
    assert excinfo.value.code is AIErrorCode.INVALID_RESPONSE


def test_structured_output_accepts_code_fence() -> None:
    raw = '```json\n{"summary": "ok", "criteria": []}\n```'
    assert parse_structured(raw, BandFeedback, provider="t").summary == "ok"


def test_missing_structured_fixture_is_an_error_not_fake_data() -> None:
    gateway, _ = _gateway(DeterministicMockProvider())
    with pytest.raises(AIProviderError) as excinfo:
        asyncio.run(
            gateway.generate_structured(StructuredOutputRequest(prompt="x", schema=BandFeedback))
        )
    assert excinfo.value.code is AIErrorCode.INVALID_REQUEST


def test_cost_unknown_without_configured_price() -> None:
    estimator = CostEstimator()
    assert estimator.estimate("mock", "m", Usage(input_tokens=10)) is None


def test_cost_estimation_with_configured_price() -> None:
    estimator = CostEstimator(
        {
            ("p", "m"): ModelPrice(
                input_per_million_tokens=Decimal(2), output_per_million_tokens=Decimal(8)
            )
        }
    )
    cost = estimator.estimate("p", "m", Usage(input_tokens=500_000, output_tokens=250_000))
    assert cost == Decimal(3)
    # A billed dimension with no price makes the total unknown rather than understated.
    assert estimator.estimate("p", "m", Usage(audio_seconds=30)) is None


def test_provider_not_configured_by_default() -> None:
    gateway = build_gateway(AIEngineConfig())
    with pytest.raises(AIProviderError) as excinfo:
        asyncio.run(gateway.generate_text(TextGenerationRequest(prompt="hi")))
    assert excinfo.value.code is AIErrorCode.PROVIDER_NOT_CONFIGURED


def test_mock_refused_in_production() -> None:
    with pytest.raises(ValueError, match="tests only"):
        AIEngineConfig(provider="mock", is_production=True)


def test_registry_selection_and_capability_errors() -> None:
    class TextOnly:
        name = "text-only"
        capabilities = frozenset({Capability.TEXT_GENERATION})

        async def generate_text(self, request: TextGenerationRequest) -> TextGenerationResult:
            return TextGenerationResult(text="t", provider=self.name, model="m", usage=Usage())

    registry = ProviderRegistry()
    registry.register(TextOnly())
    assert registry.select(Capability.TEXT_GENERATION).name == "text-only"
    assert registry.capability_matrix() == {"text-only": ["text_generation"]}
    with pytest.raises(AIProviderError) as excinfo:
        registry.select(Capability.EMBEDDINGS)
    assert excinfo.value.code is AIErrorCode.CAPABILITY_NOT_SUPPORTED
    with pytest.raises(AIProviderError):
        registry.select(Capability.TEXT_GENERATION, preferred="missing")
    with pytest.raises(ValueError, match="already registered"):
        registry.register(TextOnly())


def test_registry_rejects_false_capability_claims() -> None:
    class Liar:
        name = "liar"
        capabilities = frozenset({Capability.EMBEDDINGS})

    with pytest.raises(ValueError, match="unimplemented"):
        ProviderRegistry().register(Liar())


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (401, "authentication"),
        (403, "permission_denied"),
        (429, "rate_limited"),
        (503, "unavailable"),
        (422, "invalid_request"),
        (418, "unknown"),
    ],
)
def test_http_status_normalisation(status: int, code: str) -> None:
    assert code_for_http_status(status).value == code


@pytest.mark.parametrize(
    "factory",
    [
        lambda: TextGenerationRequest(prompt="   "),
        lambda: TextGenerationRequest(prompt="x", temperature=3),
        lambda: TextGenerationRequest(prompt="x", max_output_tokens=0),
        lambda: SpeechToTextRequest(audio=b"", mime_type="audio/wav"),
        lambda: EmbeddingRequest(texts=[]),
    ],
)
def test_request_validation(factory: object) -> None:
    with pytest.raises(ValueError):
        factory()  # type: ignore[operator]  # pyright: ignore[reportCallIssue]
