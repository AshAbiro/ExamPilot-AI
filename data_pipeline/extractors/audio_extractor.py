"""Audio metadata extraction (WAV/MP3) and authorized transcription hook (Phase 1.4)."""

from __future__ import annotations

import io
import wave
from typing import Any

from data_pipeline.extractors.base import (
    ExtractedDocumentData,
    ExtractionError,
    RawExtractedBlock,
    SegmentType,
    TranscriptionHook,
)
from data_pipeline.validators.file_types import FileKind

_MPEG_BITRATES_V1_L3 = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0)
_MPEG_SAMPLE_RATES_V1 = (44100, 48000, 32000, 0)


def _extract_wav_metadata(data: bytes) -> dict[str, Any]:
    try:
        with wave.open(io.BytesIO(data), "rb") as wav:
            frames = wav.getnframes()
            rate = wav.getframerate()
            channels = wav.getnchannels()
            width = wav.getsampwidth()
    except (wave.Error, EOFError) as exc:
        raise ExtractionError("malformed_wav", f"invalid WAV audio: {exc}") from exc
    duration = round(frames / rate, 3) if rate > 0 else None
    return {
        "format": "wav",
        "channels": channels,
        "sample_rate_hz": rate,
        "sample_width_bytes": width,
        "frame_count": frames,
        "duration_seconds": duration,
    }


def _parse_id3v2_size(header: bytes) -> int:
    if len(header) < 10 or not header.startswith(b"ID3"):
        return 0
    size_bytes = header[6:10]
    if any(b & 0x80 for b in size_bytes):
        return 0
    return (
        ((size_bytes[0] & 0x7F) << 21)
        | ((size_bytes[1] & 0x7F) << 14)
        | ((size_bytes[2] & 0x7F) << 7)
        | (size_bytes[3] & 0x7F)
    ) + 10


def _extract_mp3_metadata(data: bytes) -> dict[str, Any]:
    offset = _parse_id3v2_size(data[:10]) if data.startswith(b"ID3") else 0
    pos = min(offset, len(data))
    bitrate_kbps: int | None = None
    sample_rate_hz: int | None = None
    while pos + 4 <= len(data):
        b0, b1, b2 = data[pos], data[pos + 1], data[pos + 2]
        if b0 == 0xFF and (b1 & 0xE0) == 0xE0:
            br_idx = (b2 >> 4) & 0x0F
            sr_idx = (b2 >> 2) & 0x03
            bitrate_kbps = _MPEG_BITRATES_V1_L3[br_idx] or None
            sample_rate_hz = _MPEG_SAMPLE_RATES_V1[sr_idx] or None
            break
        pos += 1
    if bitrate_kbps is None and not data.startswith(b"ID3"):
        raise ExtractionError("malformed_mp3", "invalid MP3 frame header")
    audio_bytes = max(0, len(data) - offset)
    duration = round((audio_bytes * 8) / (bitrate_kbps * 1000), 3) if bitrate_kbps else None
    return {
        "format": "mp3",
        "has_id3v2": data.startswith(b"ID3"),
        "bitrate_kbps": bitrate_kbps,
        "sample_rate_hz": sample_rate_hz,
        "duration_seconds": duration,
    }


def extract_audio(
    data: bytes,
    kind: FileKind,
    *,
    transcription_hook: TranscriptionHook | None = None,
) -> ExtractedDocumentData:
    if kind is FileKind.WAV:
        meta = _extract_wav_metadata(data)
    elif kind is FileKind.MP3:
        meta = _extract_mp3_metadata(data)
    else:
        raise ExtractionError("unsupported_audio", f"unsupported audio kind: {kind}")

    summary = (
        f"Audio ({meta['format'].upper()})"
        + (f", duration {meta['duration_seconds']}s" if meta.get("duration_seconds") else "")
        + (f", {meta['sample_rate_hz']} Hz" if meta.get("sample_rate_hz") else "")
    )
    blocks: list[RawExtractedBlock] = [
        RawExtractedBlock(segment_type=SegmentType.METADATA, content=summary, metadata=meta)
    ]

    if transcription_hook is not None:
        transcript = (transcription_hook(data, kind.value) or "").strip()
        if transcript:
            meta["transcribed"] = True
            blocks.append(
                RawExtractedBlock(segment_type=SegmentType.TRANSCRIPT_CUE, content=transcript)
            )
    else:
        meta["transcribed"] = False

    return ExtractedDocumentData(
        extractor_name=f"audio_{kind.value}_extractor",
        blocks=tuple(blocks),
        structured_metadata=meta,
    )
