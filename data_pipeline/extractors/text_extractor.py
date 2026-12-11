"""Plain text and Markdown extraction preserving headings and tables (Phase 1.4)."""

from __future__ import annotations

import re

from data_pipeline.extractors.base import (
    ExtractedDocumentData,
    ExtractionError,
    RawExtractedBlock,
    SegmentType,
)

_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_TABLE_SEP_RE = re.compile(r"^\|?(\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?$")


def extract_text_or_markdown(data: bytes, *, is_markdown: bool = False) -> ExtractedDocumentData:
    try:
        raw = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ExtractionError("invalid_utf8", "text document is not valid UTF-8") from exc
    if not raw.strip():
        raise ExtractionError("empty_document", "text document is empty")

    blocks: list[RawExtractedBlock] = []
    title: str | None = None
    current_heading: str | None = None
    para_lines: list[str] = []
    table_lines: list[str] = []

    def flush_para() -> None:
        if para_lines:
            text = "\n".join(para_lines).strip()
            para_lines.clear()
            if text:
                blocks.append(
                    RawExtractedBlock(
                        segment_type=SegmentType.PARAGRAPH,
                        content=text,
                        heading=current_heading,
                    )
                )

    def flush_table() -> None:
        if table_lines:
            cleaned_rows = [line for line in table_lines if not _TABLE_SEP_RE.match(line.strip())]
            table_lines.clear()
            if cleaned_rows:
                blocks.append(
                    RawExtractedBlock(
                        segment_type=SegmentType.TABLE,
                        content="\n".join(cleaned_rows),
                        heading=current_heading,
                    )
                )

    for line in raw.replace("\r\n", "\n").split("\n"):
        stripped = line.strip()
        if is_markdown:
            hm = _MD_HEADING_RE.match(stripped)
            if hm:
                flush_para()
                flush_table()
                heading_text = hm.group(2).strip()
                if title is None and len(hm.group(1)) == 1:
                    title = heading_text
                current_heading = heading_text
                blocks.append(
                    RawExtractedBlock(
                        segment_type=SegmentType.HEADING,
                        content=heading_text,
                        heading=heading_text,
                    )
                )
                continue
            if stripped.startswith("|") and stripped.endswith("|") and "|" in stripped[1:-1]:
                flush_para()
                table_lines.append(stripped)
                continue
        if not stripped:
            flush_para()
            flush_table()
        else:
            flush_table()
            para_lines.append(stripped)

    flush_para()
    flush_table()

    return ExtractedDocumentData(
        extractor_name="markdown_extractor" if is_markdown else "text_extractor",
        blocks=tuple(blocks),
        title=title,
    )
