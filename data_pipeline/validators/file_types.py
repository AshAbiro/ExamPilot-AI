"""File-type validation by content sniffing (magic bytes), not by extension.

A file is accepted only if its sniffed kind is allowed *and* agrees with the
declared Content-Type (when one is given). This blocks e.g. an executable served
as ``application/pdf``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import StrEnum


class FileKind(StrEnum):
    PDF = "pdf"
    PNG = "png"
    JPEG = "jpeg"
    GIF = "gif"
    ZIP = "zip"  # also DOCX/XLSX/EPUB containers
    MP3 = "mp3"
    WAV = "wav"
    HTML = "html"
    JSON = "json"
    TEXT = "text"
    EXECUTABLE = "executable"
    UNKNOWN = "unknown"


_MAGIC: tuple[tuple[bytes, FileKind], ...] = (
    (b"%PDF-", FileKind.PDF),
    (b"\x89PNG\r\n\x1a\n", FileKind.PNG),
    (b"\xff\xd8\xff", FileKind.JPEG),
    (b"GIF87a", FileKind.GIF),
    (b"GIF89a", FileKind.GIF),
    (b"PK\x03\x04", FileKind.ZIP),
    (b"ID3", FileKind.MP3),
    (b"MZ", FileKind.EXECUTABLE),
    (b"\x7fELF", FileKind.EXECUTABLE),
)

_CONTENT_TYPES: dict[str, FileKind] = {
    "application/pdf": FileKind.PDF,
    "image/png": FileKind.PNG,
    "image/jpeg": FileKind.JPEG,
    "image/gif": FileKind.GIF,
    "application/zip": FileKind.ZIP,
    "application/epub+zip": FileKind.ZIP,
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": FileKind.ZIP,
    "audio/mpeg": FileKind.MP3,
    "audio/wav": FileKind.WAV,
    "audio/x-wav": FileKind.WAV,
    "text/html": FileKind.HTML,
    "application/xhtml+xml": FileKind.HTML,
    "application/json": FileKind.JSON,
    "text/plain": FileKind.TEXT,
}


def sniff(head: bytes) -> FileKind:
    """Identify a file from its first bytes (pass at least 512 bytes when available)."""
    for magic, kind in _MAGIC:
        if head.startswith(magic):
            return kind
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return FileKind.WAV
    if head[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return FileKind.MP3
    try:
        text = head.decode("utf-8")
    except UnicodeDecodeError:
        # A multi-byte character may be cut at the buffer boundary.
        try:
            text = head[:-3].decode("utf-8")
        except UnicodeDecodeError:
            return FileKind.UNKNOWN
    stripped = text.lstrip("﻿ \t\r\n").lower()
    if stripped.startswith(("<!doctype html", "<html")):
        return FileKind.HTML
    if stripped.startswith(("{", "[")):
        try:
            json.loads(text)
        except ValueError:
            return FileKind.TEXT
        return FileKind.JSON
    if "\x00" in text:
        return FileKind.UNKNOWN
    return FileKind.TEXT


def kind_for_content_type(content_type: str | None) -> FileKind | None:
    if not content_type:
        return None
    return _CONTENT_TYPES.get(content_type.split(";", 1)[0].strip().lower(), FileKind.UNKNOWN)


@dataclass(frozen=True, slots=True)
class FileTypeVerdict:
    accepted: bool
    sniffed: FileKind
    declared: FileKind | None
    reason: str | None = None


def validate_file_type(
    head: bytes, declared_content_type: str | None, allowed: frozenset[FileKind]
) -> FileTypeVerdict:
    sniffed = sniff(head)
    declared = kind_for_content_type(declared_content_type)
    if sniffed is FileKind.EXECUTABLE:
        return FileTypeVerdict(False, sniffed, declared, "executable content is never accepted")
    if sniffed not in allowed:
        return FileTypeVerdict(False, sniffed, declared, f"file kind '{sniffed}' is not allowed")
    # JSON is a valid subtype of text; HTML may be served as text/plain by some servers.
    compatible: set[FileKind] = {sniffed}
    if sniffed in (FileKind.JSON, FileKind.HTML):
        compatible.add(FileKind.TEXT)
    if declared is not None and declared not in compatible:
        return FileTypeVerdict(
            False,
            sniffed,
            declared,
            f"declared type '{declared}' does not match content '{sniffed}'",
        )
    return FileTypeVerdict(True, sniffed, declared)
