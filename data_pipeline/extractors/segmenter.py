"""Educational content segmentation, quality scoring, and content fingerprinting (Phase 1.4)."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from data_pipeline.cleaners.text_normalizer import analyze_text, normalize_text
from data_pipeline.discovery.models import Label
from data_pipeline.extractors.base import RawExtractedBlock, SegmentType

_QUESTION_RE = re.compile(
    r"^(?:Q(?:uestion)?\s*\d+[\).:\-]|\d{1,3}[\).]\s|"
    r"\u09aa\u09cd\u09b0\u09b6\u09cd\u09a8\s*[\u09e6-\u09ef\d]+|[\u09e6-\u09ef]{1,3}[\).]\s)",
    re.IGNORECASE,
)
_ANSWER_RE = re.compile(
    r"^(?:Ans(?:wer)?|Correct\s+Answer|Key|উত্তর)\s*[:\-]\s*(.+)$",
    re.IGNORECASE,
)
_PASSAGE_RE = re.compile(r"^(?:Passage|Reading\s+Passage|Text)\s*\d*[:\s\-]", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class ProcessedSegmentData:
    position: int
    segment_type: SegmentType
    heading: str | None
    page_number: int | None
    content: str
    normalized_content: str
    content_checksum: str
    language: str
    metadata: dict[str, Any] = field(default_factory=dict[str, Any])


@dataclass(frozen=True, slots=True)
class QualityAssessment:
    score: float
    flags: tuple[str, ...]
    word_count: int
    char_count: int
    bangla_ratio: float
    alpha_ratio: float
    duplicate_line_ratio: float


def content_shingle_fingerprint(text: str, *, k: int = 5) -> str:
    """Deterministic near-duplicate fingerprint over normalized word k-shingles."""
    words = [w for w in normalize_text(text).casefold().split() if w]
    if not words:
        return hashlib.sha256(b"").hexdigest()
    shingles = {" ".join(words[i : i + k]) for i in range(max(1, len(words) - k + 1))}
    canonical = "\n".join(sorted(shingles)[:200])
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _classify_block(block: RawExtractedBlock) -> tuple[SegmentType, str]:
    text = block.content.strip()
    if block.segment_type in (
        SegmentType.HEADING,
        SegmentType.TABLE,
        SegmentType.METADATA,
        SegmentType.TRANSCRIPT_CUE,
        SegmentType.QUESTION,
        SegmentType.ANSWER,
    ):
        return block.segment_type, text
    if _ANSWER_RE.match(text):
        return SegmentType.ANSWER, text
    if _PASSAGE_RE.match(text):
        return SegmentType.PASSAGE, text
    if _QUESTION_RE.match(text):
        return SegmentType.QUESTION, text
    if len(text.split()) >= 60 and text.endswith((".", "?", "!", "।")):
        return SegmentType.PASSAGE, text
    return block.segment_type, text


def segment_blocks(
    blocks: tuple[RawExtractedBlock, ...],
    *,
    detect_lang_fn: Callable[[str], Label],
) -> list[ProcessedSegmentData]:
    segments: list[ProcessedSegmentData] = []
    pos = 0
    for block in blocks:
        # Split multi-line paragraphs when questions or answers share a block.
        lines = (
            [block.content]
            if block.segment_type in (SegmentType.TABLE, SegmentType.HEADING, SegmentType.METADATA)
            else [chunk for chunk in block.content.split("\n\n") if chunk.strip()]
        )
        for chunk in lines:
            cleaned = normalize_text(chunk)
            if not cleaned:
                continue
            seg_type, content = _classify_block(
                RawExtractedBlock(
                    segment_type=block.segment_type,
                    content=cleaned,
                    heading=block.heading,
                    page_number=block.page_number,
                    metadata=block.metadata,
                )
            )
            pos += 1
            lang_label = detect_lang_fn(content)
            segments.append(
                ProcessedSegmentData(
                    position=pos,
                    segment_type=seg_type,
                    heading=block.heading,
                    page_number=block.page_number,
                    content=content,
                    normalized_content=content.casefold(),
                    content_checksum=hashlib.sha256(content.encode("utf-8")).hexdigest(),
                    language=lang_label.value,
                    metadata=dict(block.metadata),
                )
            )
    return segments


def assess_content_quality(
    full_text: str,
    *,
    needs_ocr: bool = False,
    has_audio_only: bool = False,
) -> QualityAssessment:
    metrics = analyze_text(full_text)
    lines = [line.strip() for line in metrics.text.split("\n") if line.strip()]
    unique_lines = len(set(lines))
    dup_ratio = round(1.0 - (unique_lines / len(lines)), 4) if len(lines) > 1 else 0.0

    flags: list[str] = []
    score = 1.0
    if needs_ocr:
        flags.append("needs_ocr")
        score -= 0.6
    if has_audio_only:
        flags.append("audio_metadata_only")
        score -= 0.2
    if metrics.word_count == 0:
        flags.append("empty_text")
        score = 0.0
    elif metrics.word_count < 15:
        flags.append("very_short_text")
        score -= 0.35
    if metrics.alpha_ratio < 0.35 and not has_audio_only and metrics.word_count > 0:
        flags.append("low_alphabetic_ratio")
        score -= 0.25
    if dup_ratio > 0.5:
        flags.append("high_line_repetition")
        score -= 0.2
    if "\ufffd" in metrics.text:
        flags.append("replacement_characters_present")
        score -= 0.2

    return QualityAssessment(
        score=round(max(0.0, min(1.0, score)), 3),
        flags=tuple(flags),
        word_count=metrics.word_count,
        char_count=metrics.char_count,
        bangla_ratio=metrics.bangla_ratio,
        alpha_ratio=metrics.alpha_ratio,
        duplicate_line_ratio=dup_ratio,
    )
