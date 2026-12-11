"""PDF text extraction with scanned-document detection and optional OCR hook (Phase 1.4).

Uses ``pypdf`` when installed, and falls back to a bounded pure-Python PDF parser
for uncompressed and FlateDecode text streams so extraction works even in minimal
environments without C extensions. Never fabricates missing text or page numbers.
"""

from __future__ import annotations

import io
import re
import zlib
from typing import Any

try:
    import pypdf  # type: ignore[import-not-found]
except ImportError:  # optional extra; pure-Python fallback is built in
    pypdf = None  # type: ignore[assignment]

from data_pipeline.extractors.base import (
    ExtractedDocumentData,
    ExtractionError,
    OcrHook,
    RawExtractedBlock,
    SegmentType,
)

_MAX_STREAM_DECODE = 10 * 1024 * 1024
_OBJ_RE = re.compile(rb"(\d+)\s+\d+\s+obj\b(.*?)endobj", re.DOTALL)
_STREAM_RE = re.compile(rb"<<(.*?)>>\s*stream\r?\n(.*?)\r?\n?endstream", re.DOTALL)
_TYPE_PAGE_RE = re.compile(rb"/Type\s*/Page\b(?!s)")
_CONTENTS_RE = re.compile(rb"/Contents\s+(?:(\d+)\s+\d+\s+R|\[(.*?)\])", re.DOTALL)
_REF_RE = re.compile(rb"(\d+)\s+\d+\s+R")
_IMAGE_RE = re.compile(rb"/Subtype\s*/Image\b")
_BT_ET_RE = re.compile(rb"BT\b(.*?)ET\b", re.DOTALL)


def _decode_pdf_literal(raw: bytes) -> str:
    out = bytearray()
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == 0x5C and i + 1 < n:  # backslash
            nxt = raw[i + 1]
            escapes = {
                ord("n"): 10,
                ord("r"): 13,
                ord("t"): 9,
                ord("b"): 8,
                ord("f"): 12,
                ord("("): 40,
                ord(")"): 41,
                ord("\\"): 92,
            }
            if nxt in escapes:
                out.append(escapes[nxt])
                i += 2
                continue
            if 0x30 <= nxt <= 0x37:  # octal
                oct_digits = raw[i + 1 : i + 4]
                m = re.match(rb"[0-7]{1,3}", oct_digits)
                if m:
                    out.append(int(m.group(0), 8) & 0xFF)
                    i += 1 + len(m.group(0))
                    continue
            out.append(nxt)
            i += 2
            continue
        out.append(ch)
        i += 1
    if out.startswith(b"\xfe\xff"):
        return out[2:].decode("utf-16-be", errors="replace")
    try:
        return out.decode("utf-8")
    except UnicodeDecodeError:
        return out.decode("latin-1", errors="replace")


def _decode_pdf_hex(raw: bytes) -> str:
    cleaned = re.sub(rb"\s+", b"", raw)
    if len(cleaned) % 2 == 1:
        cleaned += b"0"
    try:
        data = bytes.fromhex(cleaned.decode("ascii"))
    except ValueError:
        return ""
    if data.startswith(b"\xfe\xff"):
        return data[2:].decode("utf-16-be", errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1", errors="replace")


def _extract_text_from_stream(stream_bytes: bytes) -> str:
    fragments: list[str] = []
    for bt_match in _BT_ET_RE.finditer(stream_bytes):
        block = bt_match.group(1)
        pos = 0
        line_parts: list[str] = []
        n = len(block)
        while pos < n:
            b = block[pos]
            if b == 0x28:  # '(' literal string
                depth = 1
                start = pos + 1
                pos += 1
                while pos < n and depth > 0:
                    if block[pos] == 0x5C:
                        pos += 2
                        continue
                    if block[pos] == 0x28:
                        depth += 1
                    elif block[pos] == 0x29:
                        depth -= 1
                    pos += 1
                lit = block[start : pos - 1] if depth == 0 else block[start:pos]
                line_parts.append(_decode_pdf_literal(lit))
                continue
            if b == 0x3C and pos + 1 < n and block[pos + 1] != 0x3C:  # '<hex>'
                end = block.find(b">", pos + 1)
                if end != -1:
                    line_parts.append(_decode_pdf_hex(block[pos + 1 : end]))
                    pos = end + 1
                    continue
            if block[pos : pos + 2] in (b"T*", b"Td", b"TD") and line_parts:
                fragments.append("".join(line_parts))
                line_parts.clear()
            pos += 1
        if line_parts:
            fragments.append("".join(line_parts))
    return "\n".join(part for part in fragments if part.strip())


def _inflate_stream(dict_bytes: bytes, body: bytes) -> bytes:
    if b"/FlateDecode" in dict_bytes:
        decomp = zlib.decompressobj()
        out = decomp.decompress(body, _MAX_STREAM_DECODE + 1)
        if len(out) > _MAX_STREAM_DECODE:
            raise ExtractionError("pdf_stream_too_large", "PDF stream exceeds decode cap")
        return out
    return body


def _extract_with_pypdf(data: bytes) -> tuple[list[str], int, bool] | None:
    if pypdf is None:
        return None
    try:
        pdf_module: Any = pypdf
        reader: Any = pdf_module.PdfReader(io.BytesIO(data), strict=False)
        raw_pages: list[Any] = list(reader.pages)
        pages = [str(page.extract_text() or "") for page in raw_pages]
        has_images = any(bool(getattr(page, "images", ())) for page in raw_pages)
        return pages, len(raw_pages), has_images
    except Exception as exc:
        raise ExtractionError("malformed_pdf", f"could not parse PDF: {exc}") from exc


def _page_text(body: bytes, streams: dict[int, bytes]) -> str:
    cm = _CONTENTS_RE.search(body)
    if not cm:
        return ""
    refs: list[int] = []
    if cm.group(1):
        refs.append(int(cm.group(1)))
    elif cm.group(2):
        refs.extend(int(r.group(1)) for r in _REF_RE.finditer(cm.group(2)))
    parts = [_extract_text_from_stream(streams.get(ref, b"")) for ref in refs]
    return "\n".join(p for p in parts if p.strip())


def _extract_pure_python(data: bytes) -> tuple[list[str], int, bool]:
    if not data.startswith(b"%PDF-") or (b"%%EOF" not in data[-4096:] and b"endobj" not in data):
        raise ExtractionError("malformed_pdf", "file is not a valid PDF document")

    objects: dict[int, bytes] = {
        int(match.group(1)): match.group(2) for match in _OBJ_RE.finditer(data)
    }
    has_images = bool(_IMAGE_RE.search(data))
    streams: dict[int, bytes] = {}
    for obj_num, body in objects.items():
        sm = _STREAM_RE.search(body)
        if not sm:
            continue
        try:
            streams[obj_num] = _inflate_stream(sm.group(1), sm.group(2))
        except zlib.error:
            streams[obj_num] = b""

    page_texts = [
        _page_text(objects[obj_num], streams)
        for obj_num in sorted(objects)
        if _TYPE_PAGE_RE.search(objects[obj_num])
    ]

    if not page_texts:
        non_empty = [
            t for t in (_extract_text_from_stream(s) for s in streams.values()) if t.strip()
        ]
        if non_empty:
            page_texts = non_empty
        elif not objects and not streams:
            raise ExtractionError("malformed_pdf", "PDF contains no readable objects")
        else:
            page_texts = [""]

    return page_texts, len(page_texts), has_images


def extract_pdf(data: bytes, *, ocr_hook: OcrHook | None = None) -> ExtractedDocumentData:
    if not data.startswith(b"%PDF-"):
        raise ExtractionError("malformed_pdf", "missing %PDF- header")

    pypdf_result = _extract_with_pypdf(data)
    if pypdf_result is not None:
        pages, page_count, has_images = pypdf_result
        extractor_name = "pypdf"
    else:
        pages, page_count, has_images = _extract_pure_python(data)
        extractor_name = "pure_python_pdf"

    blocks: list[RawExtractedBlock] = []
    empty_pages = 0
    ocr_used = False
    for page_num, text in enumerate(pages, start=1):
        stripped = text.strip()
        if not stripped and ocr_hook is not None:
            ocr_text = (ocr_hook(data, page_num) or "").strip()
            if ocr_text:
                stripped = ocr_text
                ocr_used = True
        if not stripped:
            empty_pages += 1
            continue
        blocks.append(
            RawExtractedBlock(
                segment_type=SegmentType.PARAGRAPH,
                content=stripped,
                page_number=page_num,
            )
        )

    total_chars = sum(len(b.content) for b in blocks)
    is_scanned = (page_count > 0 and total_chars < 20) or (
        has_images and empty_pages == page_count and total_chars == 0
    )
    meta: dict[str, Any] = {
        "page_count": page_count,
        "empty_pages": empty_pages,
        "has_images": has_images,
        "ocr_used": ocr_used,
    }
    return ExtractedDocumentData(
        extractor_name=extractor_name,
        blocks=tuple(blocks),
        page_count=page_count,
        needs_ocr=is_scanned and not ocr_used,
        is_scanned=is_scanned,
        structured_metadata=meta,
    )
