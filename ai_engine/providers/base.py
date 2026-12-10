"""Typed capability interfaces for AI providers.

A provider declares the capabilities it implements; the gateway selects a
provider per capability. Adapters for OpenAI, Gemini, Anthropic, Ollama, Hugging
Face, Faster Whisper and TTS/pronunciation services are PLANNED (see
docs/AI_ARCHITECTURE.md); only the deterministic test mock exists in Phase 1.1.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol, runtime_checkable

from pydantic import BaseModel


class Capability(StrEnum):
    TEXT_GENERATION = "text_generation"
    STRUCTURED_OUTPUT = "structured_output"
    SPEECH_TO_TEXT = "speech_to_text"
    TEXT_TO_SPEECH = "text_to_speech"
    EMBEDDINGS = "embeddings"
    PRONUNCIATION_ASSESSMENT = "pronunciation_assessment"


@dataclass(frozen=True, slots=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    audio_seconds: float = 0.0
    characters: int = 0


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


@dataclass(frozen=True, slots=True)
class TextGenerationRequest:
    prompt: str
    system: str | None = None
    max_output_tokens: int = 1024
    temperature: float = 0.0
    language: str | None = None  # "en", "bn", or None
    model: str | None = None
    tags: Mapping[str, str] = field(default_factory=dict[str, str])

    def __post_init__(self) -> None:
        _require(bool(self.prompt.strip()), "prompt must not be empty")
        _require(1 <= self.max_output_tokens <= 32_000, "max_output_tokens out of range")
        _require(0.0 <= self.temperature <= 2.0, "temperature out of range")


@dataclass(frozen=True, slots=True)
class TextGenerationResult:
    text: str
    provider: str
    model: str
    usage: Usage


@dataclass(frozen=True, slots=True)
class StructuredOutputRequest[T: BaseModel]:
    prompt: str
    schema: type[T]
    system: str | None = None
    max_output_tokens: int = 2048
    model: str | None = None

    def __post_init__(self) -> None:
        _require(bool(self.prompt.strip()), "prompt must not be empty")


@dataclass(frozen=True, slots=True)
class StructuredOutputResult[T: BaseModel]:
    value: T
    raw_text: str
    provider: str
    model: str
    usage: Usage


@dataclass(frozen=True, slots=True)
class SpeechToTextRequest:
    audio: bytes
    mime_type: str
    language: str | None = None

    def __post_init__(self) -> None:
        _require(len(self.audio) > 0, "audio must not be empty")


@dataclass(frozen=True, slots=True)
class SpeechToTextResult:
    transcript: str
    language: str | None
    provider: str
    model: str
    usage: Usage


@dataclass(frozen=True, slots=True)
class TextToSpeechRequest:
    text: str
    language: str = "en"
    voice: str | None = None

    def __post_init__(self) -> None:
        _require(bool(self.text.strip()), "text must not be empty")


@dataclass(frozen=True, slots=True)
class TextToSpeechResult:
    audio: bytes
    mime_type: str
    provider: str
    model: str
    usage: Usage


@dataclass(frozen=True, slots=True)
class EmbeddingRequest:
    texts: Sequence[str]
    model: str | None = None

    def __post_init__(self) -> None:
        _require(len(self.texts) > 0, "texts must not be empty")


@dataclass(frozen=True, slots=True)
class EmbeddingResult:
    vectors: list[list[float]]
    dimensions: int
    provider: str
    model: str
    usage: Usage


@dataclass(frozen=True, slots=True)
class PronunciationAssessmentRequest:
    audio: bytes
    reference_text: str
    language: str = "en"

    def __post_init__(self) -> None:
        _require(len(self.audio) > 0, "audio must not be empty")
        _require(bool(self.reference_text.strip()), "reference_text must not be empty")


@dataclass(frozen=True, slots=True)
class PronunciationAssessmentResult:
    # Provider scores normalised to [0, 1]. Not an IELTS band and never presented as one.
    overall: float
    accuracy: float
    fluency: float
    provider: str
    model: str
    usage: Usage


@runtime_checkable
class AIProvider(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def capabilities(self) -> frozenset[Capability]: ...


@runtime_checkable
class TextGenerator(Protocol):
    async def generate_text(self, request: TextGenerationRequest) -> TextGenerationResult: ...


@runtime_checkable
class StructuredGenerator(Protocol):
    async def generate_raw_structured[T: BaseModel](
        self, request: StructuredOutputRequest[T]
    ) -> tuple[str, str, Usage]:
        """Return (raw JSON text, model, usage). The gateway validates the JSON."""
        ...


@runtime_checkable
class SpeechToText(Protocol):
    async def transcribe(self, request: SpeechToTextRequest) -> SpeechToTextResult: ...


@runtime_checkable
class TextToSpeech(Protocol):
    async def synthesize(self, request: TextToSpeechRequest) -> TextToSpeechResult: ...


@runtime_checkable
class Embedder(Protocol):
    async def embed(self, request: EmbeddingRequest) -> EmbeddingResult: ...


@runtime_checkable
class PronunciationAssessor(Protocol):
    async def assess_pronunciation(
        self, request: PronunciationAssessmentRequest
    ) -> PronunciationAssessmentResult: ...


CAPABILITY_PROTOCOLS: dict[Capability, type] = {
    Capability.TEXT_GENERATION: TextGenerator,
    Capability.STRUCTURED_OUTPUT: StructuredGenerator,
    Capability.SPEECH_TO_TEXT: SpeechToText,
    Capability.TEXT_TO_SPEECH: TextToSpeech,
    Capability.EMBEDDINGS: Embedder,
    Capability.PRONUNCIATION_ASSESSMENT: PronunciationAssessor,
}
