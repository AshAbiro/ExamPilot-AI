"""Unified educational content preprocessing pipeline (Phase 1.4)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from data_pipeline.classification.language import detect_language
from data_pipeline.cleaners.text_normalizer import normalize_text
from data_pipeline.deduplication.checksums import sha256_bytes
from data_pipeline.discovery.models import Label
from data_pipeline.extractors.audio_extractor import extract_audio
from data_pipeline.extractors.base import (
    ExtractedDocumentData,
    ExtractionError,
    ExtractionProvenance,
    OcrHook,
    TranscriptionHook,
)
from data_pipeline.extractors.docx_extractor import extract_docx
from data_pipeline.extractors.html_extractor import extract_html
from data_pipeline.extractors.pdf_extractor import extract_pdf
from data_pipeline.extractors.segmenter import (
    ProcessedSegmentData,
    QualityAssessment,
    assess_content_quality,
    content_shingle_fingerprint,
    segment_blocks,
)
from data_pipeline.extractors.tabular_extractor import extract_csv, extract_json
from data_pipeline.extractors.text_extractor import extract_text_or_markdown
from data_pipeline.validators.file_types import FileKind

PROCESSOR_VERSION = "1.4.0"


@dataclass(frozen=True, slots=True)
class ProcessedDocumentResult:
    provenance: ExtractionProvenance
    extractor_name: str
    language: str
    page_count: int | None
    title: str | None
    extracted_text: str
    text_checksum: str
    shingle_fingerprint: str
    needs_ocr: bool
    is_scanned: bool
    quality: QualityAssessment
    segments: tuple[ProcessedSegmentData, ...]
    structured_metadata: dict[str, Any] = field(default_factory=dict[str, Any])


def preprocess_bytes(
    data: bytes,
    *,
    file_kind: FileKind,
    resource_id: str,
    source_url: str,
    publisher: str,
    license_identifier: str | None = None,
    processing_version: str = PROCESSOR_VERSION,
    language_hints: tuple[str, ...] = (),
    ocr_hook: OcrHook | None = None,
    transcription_hook: TranscriptionHook | None = None,
) -> ProcessedDocumentResult:
    if not data:
        raise ExtractionError("empty_payload", "cannot preprocess empty payload")

    raw_checksum = sha256_bytes(data)
    doc: ExtractedDocumentData
    if file_kind is FileKind.PDF:
        doc = extract_pdf(data, ocr_hook=ocr_hook)
    elif file_kind is FileKind.HTML:
        doc = extract_html(data)
    elif file_kind is FileKind.TEXT:
        doc = extract_text_or_markdown(data, is_markdown=False)
    elif file_kind is FileKind.MARKDOWN:
        doc = extract_text_or_markdown(data, is_markdown=True)
    elif file_kind is FileKind.CSV:
        doc = extract_csv(data)
    elif file_kind is FileKind.JSON:
        doc = extract_json(data)
    elif file_kind is FileKind.DOCX:
        doc = extract_docx(data)
    elif file_kind in (FileKind.MP3, FileKind.WAV):
        doc = extract_audio(data, file_kind, transcription_hook=transcription_hook)
    elif file_kind in (FileKind.PNG, FileKind.JPEG, FileKind.GIF, FileKind.WEBP):
        ocr_text = (ocr_hook(data, 1) or "").strip() if ocr_hook is not None else ""
        from data_pipeline.extractors.base import RawExtractedBlock, SegmentType  # noqa: PLC0415

        blocks = (
            (RawExtractedBlock(SegmentType.PARAGRAPH, ocr_text, page_number=1),) if ocr_text else ()
        )
        doc = ExtractedDocumentData(
            extractor_name=f"image_{file_kind.value}_extractor",
            blocks=blocks,
            page_count=1,
            needs_ocr=not bool(ocr_text),
            is_scanned=True,
            structured_metadata={"image_format": file_kind.value, "ocr_used": bool(ocr_text)},
        )
    else:
        raise ExtractionError("unsupported_format", f"unsupported file kind: {file_kind.value}")

    def _detect(text: str) -> Label:
        return detect_language(text, hints=language_hints)

    segments = segment_blocks(doc.blocks, detect_lang_fn=_detect)
    full_text = normalize_text("\n\n".join(seg.content for seg in segments))
    lang_label = detect_language(full_text, hints=language_hints)
    has_audio_only = file_kind in (FileKind.MP3, FileKind.WAV) and not doc.structured_metadata.get(
        "transcribed", False
    )
    quality = assess_content_quality(
        full_text, needs_ocr=doc.needs_ocr, has_audio_only=has_audio_only
    )
    text_checksum = sha256_bytes(full_text.encode("utf-8"))
    shingle = content_shingle_fingerprint(full_text)

    provenance = ExtractionProvenance(
        resource_id=resource_id,
        source_url=source_url,
        publisher=publisher,
        license_identifier=license_identifier,
        content_checksum=raw_checksum,
        processing_version=processing_version,
        content_origin="extracted",
    )
    return ProcessedDocumentResult(
        provenance=provenance,
        extractor_name=doc.extractor_name,
        language=lang_label.value,
        page_count=doc.page_count,
        title=doc.title,
        extracted_text=full_text,
        text_checksum=text_checksum,
        shingle_fingerprint=shingle,
        needs_ocr=doc.needs_ocr,
        is_scanned=doc.is_scanned,
        quality=quality,
        segments=tuple(segments),
        structured_metadata=dict(doc.structured_metadata),
    )
