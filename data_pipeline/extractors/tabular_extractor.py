"""CSV and JSON educational content extraction (Phase 1.4)."""

from __future__ import annotations

import csv
import io
import json
from typing import Any, cast

from data_pipeline.extractors.base import (
    ExtractedDocumentData,
    ExtractionError,
    RawExtractedBlock,
    SegmentType,
)

_MAX_ROWS = 50_000


def extract_csv(data: bytes) -> ExtractedDocumentData:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ExtractionError("invalid_utf8", "CSV payload is not valid UTF-8") from exc
    reader = csv.reader(io.StringIO(text))
    rows: list[list[str]] = []
    try:
        for idx, row in enumerate(reader):
            if idx >= _MAX_ROWS:
                break
            if any(cell.strip() for cell in row):
                rows.append([cell.strip() for cell in row])
    except csv.Error as exc:
        raise ExtractionError("malformed_csv", f"could not parse CSV: {exc}") from exc
    if not rows:
        raise ExtractionError("empty_csv", "CSV contains no rows")

    rendered = "\n".join(" | ".join(row) for row in rows)
    return ExtractedDocumentData(
        extractor_name="csv_extractor",
        blocks=(
            RawExtractedBlock(
                segment_type=SegmentType.TABLE,
                content=rendered,
                metadata={"row_count": len(rows), "headers": rows[0]},
            ),
        ),
        structured_metadata={"row_count": len(rows), "headers": rows[0]},
    )


def extract_json(data: bytes) -> ExtractedDocumentData:
    try:
        payload: Any = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ExtractionError("malformed_json", f"could not parse JSON: {exc}") from exc

    blocks: list[RawExtractedBlock] = []
    items: list[Any] = cast("list[Any]", payload) if isinstance(payload, list) else [payload]
    for raw_item in items[:_MAX_ROWS]:
        if isinstance(raw_item, dict):
            item = cast("dict[str, Any]", raw_item)
            heading = str(item.get("title") or item.get("heading") or "") or None
            if "question" in item or "stem" in item:
                q_text = str(item.get("question") or item.get("stem") or "").strip()
                if q_text:
                    blocks.append(
                        RawExtractedBlock(
                            segment_type=SegmentType.QUESTION,
                            content=q_text,
                            heading=heading,
                            metadata={"structured_item": item},
                        )
                    )
                ans = item.get("answer") or item.get("correct_answer")
                if ans is not None and str(ans).strip():
                    blocks.append(
                        RawExtractedBlock(
                            segment_type=SegmentType.ANSWER,
                            content=str(ans).strip(),
                            heading=heading,
                        )
                    )
            else:
                text_parts = [
                    f"{k}: {v}" for k, v in item.items() if v is not None and str(v).strip()
                ]
                if text_parts:
                    blocks.append(
                        RawExtractedBlock(
                            segment_type=SegmentType.PARAGRAPH,
                            content="\n".join(text_parts),
                            heading=heading,
                        )
                    )
        elif raw_item is not None and str(raw_item).strip():
            blocks.append(
                RawExtractedBlock(segment_type=SegmentType.PARAGRAPH, content=str(raw_item))
            )

    if not blocks:
        raise ExtractionError("empty_json", "JSON payload contains no extractable text")
    return ExtractedDocumentData(
        extractor_name="json_extractor",
        blocks=tuple(blocks),
        structured_metadata={"item_count": len(items)},
    )
