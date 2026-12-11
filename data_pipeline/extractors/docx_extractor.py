"""DOCX extraction using safe ZIP inspection and defusedxml (Phase 1.4)."""

from __future__ import annotations

import io
import zipfile
from typing import Any

import defusedxml.ElementTree as SafeET

from data_pipeline.extractors.base import (
    ExtractedDocumentData,
    ExtractionError,
    RawExtractedBlock,
    SegmentType,
)
from data_pipeline.validators.file_types import FileKind, inspect_zip_container

_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _para_text(elem: Any) -> str:
    parts = [node.text for node in elem.iter(f"{_W_NS}t") if node.text]
    return "".join(parts).strip()


def _para_style(elem: Any) -> str | None:
    p_pr = elem.find(f"{_W_NS}pPr")
    if p_pr is None:
        return None
    p_style = p_pr.find(f"{_W_NS}pStyle")
    if p_style is None:
        return None
    val = p_style.attrib.get(f"{_W_NS}val")
    return str(val) if val else None


def _extract_table(tbl_elem: Any, heading: str | None) -> RawExtractedBlock | None:
    rows: list[list[str]] = []
    for tr in tbl_elem.findall(f"{_W_NS}tr"):
        cells = [
            " ".join(_para_text(p) for p in tc.findall(f"{_W_NS}p") if _para_text(p))
            for tc in tr.findall(f"{_W_NS}tc")
        ]
        if any(cells):
            rows.append(cells)
    if not rows:
        return None
    return RawExtractedBlock(
        segment_type=SegmentType.TABLE,
        content="\n".join(" | ".join(r) for r in rows),
        heading=heading,
        metadata={"rows": rows},
    )


def extract_docx(data: bytes) -> ExtractedDocumentData:
    ok, kind, reason = inspect_zip_container(data)
    if not ok or kind is not FileKind.DOCX:
        raise ExtractionError("malformed_docx", reason or "invalid DOCX container")

    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        xml_bytes = archive.read("word/document.xml")

    try:
        root = SafeET.fromstring(xml_bytes)
    except Exception as exc:
        raise ExtractionError("malformed_docx", f"invalid DOCX XML: {exc}") from exc

    body = root.find(f"{_W_NS}body")
    if body is None:
        raise ExtractionError("malformed_docx", "DOCX has no document body")

    blocks: list[RawExtractedBlock] = []
    current_heading: str | None = None
    title: str | None = None

    for child in body:
        if child.tag == f"{_W_NS}p":
            text = _para_text(child)
            if not text:
                continue
            style = (_para_style(child) or "").lower()
            is_heading = style.startswith("heading") or style == "title"
            if is_heading:
                title = title or text
                current_heading = text
            blocks.append(
                RawExtractedBlock(
                    segment_type=SegmentType.HEADING if is_heading else SegmentType.PARAGRAPH,
                    content=text,
                    heading=current_heading,
                )
            )
        elif child.tag == f"{_W_NS}tbl":
            tbl_block = _extract_table(child, current_heading)
            if tbl_block is not None:
                blocks.append(tbl_block)

    return ExtractedDocumentData(
        extractor_name="docx_extractor",
        blocks=tuple(blocks),
        title=title,
        structured_metadata={"block_count": len(blocks)},
    )
