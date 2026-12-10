"""Deterministic mock provider — FOR AUTOMATED TESTS ONLY.

Offline, free and reproducible: the same input always yields the same output.
Its outputs are placeholders and must never be shown to students as real
assessments; the gateway configuration refuses it in production.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping, Sequence

from pydantic import BaseModel

from ai_engine.errors import AIErrorCode, AIProviderError
from ai_engine.providers.base import (
    Capability,
    EmbeddingRequest,
    EmbeddingResult,
    PronunciationAssessmentRequest,
    PronunciationAssessmentResult,
    SpeechToTextRequest,
    SpeechToTextResult,
    StructuredOutputRequest,
    TextGenerationRequest,
    TextGenerationResult,
    TextToSpeechRequest,
    TextToSpeechResult,
    Usage,
)

MOCK_MODEL = "mock-deterministic-1"
EMBEDDING_DIMENSIONS = 8


def _digest(data: bytes | str) -> bytes:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return hashlib.sha256(raw).digest()


class DeterministicMockProvider:
    def __init__(
        self,
        *,
        structured_fixtures: Mapping[str, object] | None = None,
        failures: Sequence[AIErrorCode] = (),
        name: str = "mock",
    ) -> None:
        """``structured_fixtures`` maps a schema class name to the JSON-able payload to return.
        ``failures`` are raised, in order, by the next calls (to exercise retry paths)."""
        self._name = name
        self._fixtures = dict(structured_fixtures or {})
        self._failures = list(failures)
        self.calls = 0

    @property
    def name(self) -> str:
        return self._name

    @property
    def capabilities(self) -> frozenset[Capability]:
        return frozenset(Capability)

    def _start_call(self) -> None:
        self.calls += 1
        if self._failures:
            code = self._failures.pop(0)
            raise AIProviderError(code, "injected mock failure", provider=self._name)

    async def generate_text(self, request: TextGenerationRequest) -> TextGenerationResult:
        self._start_call()
        token = _digest((request.system or "") + "\x00" + request.prompt).hex()[:16]
        text = f"[mock response {token}]"
        usage = Usage(input_tokens=len(request.prompt.split()), output_tokens=3)
        return TextGenerationResult(text=text, provider=self._name, model=MOCK_MODEL, usage=usage)

    async def generate_raw_structured[T: BaseModel](
        self, request: StructuredOutputRequest[T]
    ) -> tuple[str, str, Usage]:
        self._start_call()
        if request.schema.__name__ not in self._fixtures:
            raise AIProviderError(
                AIErrorCode.INVALID_REQUEST,
                f"no mock fixture for schema {request.schema.__name__}",
                provider=self._name,
            )
        raw = json.dumps(self._fixtures[request.schema.__name__], ensure_ascii=False)
        return raw, MOCK_MODEL, Usage(input_tokens=len(request.prompt.split()), output_tokens=10)

    async def transcribe(self, request: SpeechToTextRequest) -> SpeechToTextResult:
        self._start_call()
        return SpeechToTextResult(
            transcript=f"mock transcript {_digest(request.audio).hex()[:8]}",
            language=request.language,
            provider=self._name,
            model=MOCK_MODEL,
            usage=Usage(audio_seconds=round(len(request.audio) / 32_000, 3)),
        )

    async def synthesize(self, request: TextToSpeechRequest) -> TextToSpeechResult:
        self._start_call()
        return TextToSpeechResult(
            audio=b"MOCK-AUDIO:" + _digest(request.text),
            mime_type="application/octet-stream",  # not real audio
            provider=self._name,
            model=MOCK_MODEL,
            usage=Usage(characters=len(request.text)),
        )

    async def embed(self, request: EmbeddingRequest) -> EmbeddingResult:
        self._start_call()
        vectors: list[list[float]] = []
        for text in request.texts:
            raw = [(b / 127.5) - 1.0 for b in _digest(text)[:EMBEDDING_DIMENSIONS]]
            norm = math.sqrt(sum(x * x for x in raw)) or 1.0
            vectors.append([x / norm for x in raw])
        return EmbeddingResult(
            vectors=vectors,
            dimensions=EMBEDDING_DIMENSIONS,
            provider=self._name,
            model=MOCK_MODEL,
            usage=Usage(input_tokens=sum(len(t.split()) for t in request.texts)),
        )

    async def assess_pronunciation(
        self, request: PronunciationAssessmentRequest
    ) -> PronunciationAssessmentResult:
        self._start_call()
        d = _digest(request.audio + request.reference_text.encode("utf-8"))
        return PronunciationAssessmentResult(
            overall=d[0] / 255,
            accuracy=d[1] / 255,
            fluency=d[2] / 255,
            provider=self._name,
            model=MOCK_MODEL,
            usage=Usage(audio_seconds=round(len(request.audio) / 32_000, 3)),
        )
