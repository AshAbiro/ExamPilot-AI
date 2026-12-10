"""Content checksums and exact-duplicate detection.

Phase 1.1 implements exact de-duplication (SHA-256 of content, normalised URL).
Near-duplicate detection (e.g. RapidFuzz / MinHash over extracted text) is
planned for Phase 1.4 and will plug in behind the same ``DuplicateIndex`` API.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from data_pipeline.acquisition.url_policy import normalize_url

_CHUNK = 1024 * 1024


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_chunks(chunks: Iterable[bytes]) -> str:
    digest = hashlib.sha256()
    for chunk in chunks:
        digest.update(chunk)
    return digest.hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass(frozen=True, slots=True)
class DuplicateMatch:
    reason: str  # "same_url" | "same_content"
    existing_id: str


@dataclass
class DuplicateIndex:
    """In-memory index of known URLs and checksums (DB-backed in later phases)."""

    _by_url: dict[str, str] = field(default_factory=dict[str, str])
    _by_checksum: dict[str, str] = field(default_factory=dict[str, str])

    def find(self, *, url: str | None = None, checksum: str | None = None) -> DuplicateMatch | None:
        if url is not None:
            existing = self._by_url.get(normalize_url(url))
            if existing is not None:
                return DuplicateMatch("same_url", existing)
        if checksum is not None:
            existing = self._by_checksum.get(checksum.lower())
            if existing is not None:
                return DuplicateMatch("same_content", existing)
        return None

    def add(self, record_id: str, *, url: str, checksum: str | None = None) -> None:
        match = self.find(url=url, checksum=checksum)
        if match is not None:
            raise ValueError(f"duplicate of {match.existing_id} ({match.reason})")
        self._by_url[normalize_url(url)] = record_id
        if checksum is not None:
            self._by_checksum[checksum.lower()] = record_id
