"""Shared data structures for educational content extraction (Phase 1.4)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any


class SegmentType(StrEnum):
    HEADING = "heading"
    PASSAGE = "passage"
    QUESTION = "question"
    ANSWER = "answer"
    TABLE = "table"
    TRANSCRIPT_CUE = "transcript_cue"
    PARAGRAPH = "paragraph"
    METADATA = "metadata"


class ExtractionError(ValueError):
    """Raised when an acquired file cannot be parsed safely."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class ExtractionProvenance:
    resource_id: str
    source_url: str
    publisher: str
    license_identifier: str | None
    content_checksum: str
    processing_version: str
    extracted_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    content_origin: str = "extracted"


@dataclass(frozen=True, slots=True)
class RawExtractedBlock:
    """Raw structural block yielded by a format-specific extractor.

    ``page_number`` is ``None`` for formats without pages (HTML, TXT, audio);
    it is never fabricated.
    """

    segment_type: SegmentType
    content: str
    heading: str | None = None
    page_number: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict[str, Any])


@dataclass(frozen=True, slots=True)
class ExtractedDocumentData:
    extractor_name: str
    blocks: tuple[RawExtractedBlock, ...]
    page_count: int | None = None
    title: str | None = None
    needs_ocr: bool = False
    is_scanned: bool = False
    structured_metadata: dict[str, Any] = field(default_factory=dict[str, Any])


OcrHook = Callable[[bytes, int], str]
TranscriptionHook = Callable[[bytes, str], str]
