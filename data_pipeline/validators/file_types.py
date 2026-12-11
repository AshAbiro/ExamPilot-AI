"""File-type validation by content sniffing (magic bytes) and safe container checks.

A file is accepted only if its sniffed kind is allowed *and* agrees with the
declared Content-Type (when one is given). This blocks e.g. an executable served
as ``application/pdf``, zip bombs, and path traversal inside DOCX/ZIP archives.
"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from dataclasses import dataclass
from enum import StrEnum

_DEFAULT_MAX_ZIP_ENTRIES = 500
_DEFAULT_MAX_ZIP_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
_DEFAULT_MAX_ZIP_RATIO = 100.0


class FileKind(StrEnum):
    PDF = "pdf"
    PNG = "png"
    JPEG = "jpeg"
    GIF = "gif"
    WEBP = "webp"
    ZIP = "zip"
    DOCX = "docx"
    MP3 = "mp3"
    WAV = "wav"
    HTML = "html"
    JSON = "json"
    MARKDOWN = "markdown"
    CSV = "csv"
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
    "image/webp": FileKind.WEBP,
    "application/zip": FileKind.ZIP,
    "application/epub+zip": FileKind.ZIP,
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": FileKind.DOCX,
    "audio/mpeg": FileKind.MP3,
    "audio/mp3": FileKind.MP3,
    "audio/wav": FileKind.WAV,
    "audio/x-wav": FileKind.WAV,
    "text/html": FileKind.HTML,
    "application/xhtml+xml": FileKind.HTML,
    "application/json": FileKind.JSON,
    "text/markdown": FileKind.MARKDOWN,
    "text/x-markdown": FileKind.MARKDOWN,
    "text/csv": FileKind.CSV,
    "application/csv": FileKind.CSV,
    "text/plain": FileKind.TEXT,
}

FILE_EXTENSIONS: dict[FileKind, str] = {
    FileKind.PDF: "pdf",
    FileKind.PNG: "png",
    FileKind.JPEG: "jpg",
    FileKind.GIF: "gif",
    FileKind.WEBP: "webp",
    FileKind.ZIP: "zip",
    FileKind.DOCX: "docx",
    FileKind.MP3: "mp3",
    FileKind.WAV: "wav",
    FileKind.HTML: "html",
    FileKind.JSON: "json",
    FileKind.MARKDOWN: "md",
    FileKind.CSV: "csv",
    FileKind.TEXT: "txt",
}


def sniff(head: bytes) -> FileKind:
    """Identify a file from its first bytes (pass at least 512 bytes when available)."""
    for magic, kind in _MAGIC:
        if head.startswith(magic):
            return kind
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return FileKind.WAV
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return FileKind.WEBP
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
    if "\x00" in text:
        return FileKind.UNKNOWN
    stripped = text.lstrip("\ufeff \t\r\n").lower()
    if stripped.startswith(("<!doctype html", "<html")):
        return FileKind.HTML
    if stripped.startswith(("{", "[")):
        try:
            json.loads(text)
        except ValueError:
            return FileKind.TEXT
        return FileKind.JSON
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
    # Refine text subtypes (Markdown / CSV) when declared explicitly and sniffed as TEXT.
    if sniffed is FileKind.TEXT and declared in (FileKind.MARKDOWN, FileKind.CSV):
        sniffed = FileKind(declared)
    if sniffed is FileKind.ZIP and declared is FileKind.DOCX and FileKind.DOCX in allowed:
        sniffed = FileKind.DOCX
    if sniffed not in allowed:
        return FileTypeVerdict(False, sniffed, declared, f"file kind '{sniffed}' is not allowed")
    compatible: set[FileKind] = {sniffed}
    if sniffed in (FileKind.JSON, FileKind.HTML, FileKind.MARKDOWN, FileKind.CSV):
        compatible.add(FileKind.TEXT)
    if sniffed is FileKind.DOCX:
        compatible.add(FileKind.ZIP)
    if declared is not None and declared not in compatible:
        return FileTypeVerdict(
            False,
            sniffed,
            declared,
            f"declared type '{declared}' does not match content '{sniffed}'",
        )
    return FileTypeVerdict(True, sniffed, declared)


def _is_unsafe_archive_member(name: str) -> bool:
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or (len(normalized) >= 2 and normalized[1] == ":"):
        return True
    parts = [part for part in normalized.split("/") if part]
    return ".." in parts


def inspect_zip_container(
    data: bytes,
    *,
    max_entries: int = _DEFAULT_MAX_ZIP_ENTRIES,
    max_uncompressed_bytes: int = _DEFAULT_MAX_ZIP_UNCOMPRESSED_BYTES,
    max_ratio: float = _DEFAULT_MAX_ZIP_RATIO,
) -> tuple[bool, FileKind, str | None]:
    """Validate a ZIP/DOCX container against corruption, path traversal, and zip bombs."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            if len(infos) > max_entries:
                return False, FileKind.ZIP, f"archive has too many entries ({len(infos)})"
            total_uncompressed = 0
            names: set[str] = set()
            for info in infos:
                if _is_unsafe_archive_member(info.filename):
                    return (
                        False,
                        FileKind.ZIP,
                        f"archive contains unsafe path '{info.filename}'",
                    )
                if info.file_size < 0:
                    return False, FileKind.ZIP, "archive entry has negative size"
                total_uncompressed += info.file_size
                if total_uncompressed > max_uncompressed_bytes:
                    return (
                        False,
                        FileKind.ZIP,
                        "archive uncompressed size exceeds safety limit",
                    )
                compressed = max(info.compress_size, 1)
                if info.file_size > 1024 and (info.file_size / compressed) > max_ratio:
                    return False, FileKind.ZIP, "archive compression ratio exceeds safety limit"
                names.add(info.filename)
            is_docx = "[Content_Types].xml" in names and "word/document.xml" in names
            return True, (FileKind.DOCX if is_docx else FileKind.ZIP), None
    except zipfile.BadZipFile:
        return False, FileKind.UNKNOWN, "corrupt or invalid ZIP/DOCX archive"


def _validate_text_payload(
    data: bytes, sniffed: FileKind, declared: FileKind | None
) -> tuple[FileKind, FileTypeVerdict | None]:
    if sniffed is FileKind.TEXT and declared in (FileKind.JSON, FileKind.MARKDOWN, FileKind.CSV):
        sniffed = FileKind(declared)
    if sniffed is FileKind.TEXT:
        try:
            full_text = data.decode("utf-8")
        except UnicodeDecodeError:
            return sniffed, FileTypeVerdict(
                False, FileKind.UNKNOWN, declared, "invalid UTF-8 text payload"
            )
        if "\x00" in full_text:
            return sniffed, FileTypeVerdict(
                False, FileKind.UNKNOWN, declared, "binary NUL byte in text"
            )
        stripped = full_text.lstrip("\ufeff \t\r\n")
        if declared is FileKind.JSON or stripped.startswith(("{", "[")):
            try:
                json.loads(full_text)
            except ValueError:
                if declared is FileKind.JSON:
                    return sniffed, FileTypeVerdict(
                        False, FileKind.TEXT, declared, "malformed JSON payload"
                    )
            else:
                return FileKind.JSON, None
    elif sniffed is FileKind.JSON:
        try:
            json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return sniffed, FileTypeVerdict(
                False, FileKind.UNKNOWN, declared, "malformed JSON payload"
            )
    elif sniffed is FileKind.CSV:
        try:
            list(csv.reader(io.StringIO(data.decode("utf-8"))))
        except (UnicodeDecodeError, csv.Error):
            return sniffed, FileTypeVerdict(
                False, FileKind.UNKNOWN, declared, "malformed CSV payload"
            )
    return sniffed, None


def validate_acquired_bytes(
    data: bytes,
    declared_content_type: str | None,
    allowed: frozenset[FileKind],
    *,
    max_uncompressed_bytes: int = _DEFAULT_MAX_ZIP_UNCOMPRESSED_BYTES,
) -> FileTypeVerdict:
    """Validate full acquired bytes (magic, Content-Type match, and container integrity)."""
    if not data:
        return FileTypeVerdict(False, FileKind.UNKNOWN, None, "empty payload is not allowed")

    sniffed = sniff(data[:4096])
    declared = kind_for_content_type(declared_content_type)
    if sniffed is FileKind.EXECUTABLE:
        return FileTypeVerdict(False, sniffed, declared, "executable content is never accepted")

    if sniffed is FileKind.ZIP:
        ok, container_kind, reason = inspect_zip_container(
            data, max_uncompressed_bytes=max_uncompressed_bytes
        )
        if not ok:
            return FileTypeVerdict(False, container_kind, declared, reason)
        sniffed = container_kind

    sniffed, text_error = _validate_text_payload(data, sniffed, declared)
    if text_error is not None:
        return text_error
    if sniffed is FileKind.PDF and b"%%EOF" not in data[-2048:] and b"endobj" not in data:
        return FileTypeVerdict(False, FileKind.PDF, declared, "truncated or malformed PDF payload")
    if sniffed is FileKind.WAV and (len(data) < 44 or data[12:16] != b"fmt "):
        return FileTypeVerdict(False, FileKind.WAV, declared, "malformed WAV header")
    if sniffed not in allowed:
        return FileTypeVerdict(False, sniffed, declared, f"file kind '{sniffed}' is not allowed")

    compatible: set[FileKind] = {sniffed}
    if sniffed in (FileKind.JSON, FileKind.HTML, FileKind.MARKDOWN, FileKind.CSV):
        compatible.add(FileKind.TEXT)
    if sniffed is FileKind.DOCX:
        compatible.add(FileKind.ZIP)
    if declared is not None and declared not in compatible:
        return FileTypeVerdict(
            False,
            sniffed,
            declared,
            f"declared type '{declared}' does not match content '{sniffed}'",
        )
    return FileTypeVerdict(True, sniffed, declared)
