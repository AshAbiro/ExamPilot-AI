"""Content-addressed artifact storage and quarantine with path-traversal protection."""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from data_pipeline.deduplication.checksums import sha256_bytes, sha256_file
from data_pipeline.validators.file_types import FILE_EXTENSIONS, FileKind

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,120}$")


class StorageSecurityError(ValueError):
    """Raised when a storage path or checksum violates containment rules."""


@dataclass(frozen=True, slots=True)
class StoredArtifact:
    relative_path: str
    absolute_path: Path
    sha256: str
    byte_size: int
    reused_existing: bool


@dataclass(frozen=True, slots=True)
class QuarantinedArtifact:
    relative_path: str
    absolute_path: Path
    sha256: str
    byte_size: int
    reason: str


def _validate_sha256(checksum: str) -> str:
    lowered = checksum.strip().lower()
    if not _SHA256_RE.fullmatch(lowered):
        raise StorageSecurityError("checksum must be a 64-character lowercase hex SHA-256")
    return lowered


class ArtifactStorage:
    """Manages verified acquired artifacts and quarantined payloads under a root directory."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.acquired_dir = (self.root / "acquired").resolve()
        self.quarantine_dir = (self.root / "quarantine").resolve()

    def ensure_dirs(self) -> None:
        self.acquired_dir.mkdir(parents=True, exist_ok=True)
        self.quarantine_dir.mkdir(parents=True, exist_ok=True)

    def resolve_acquired(self, relative_path: str) -> Path:
        candidate = (self.root / relative_path).resolve()
        if not candidate.is_relative_to(self.acquired_dir):
            raise StorageSecurityError("storage path escapes the acquired artifacts directory")
        return candidate

    def store_verified(
        self,
        data: bytes,
        *,
        file_kind: FileKind,
        expected_sha256: str | None = None,
    ) -> StoredArtifact:
        self.ensure_dirs()
        actual = sha256_bytes(data)
        if expected_sha256 is not None and _validate_sha256(expected_sha256) != actual:
            raise StorageSecurityError("payload checksum does not match expected SHA-256")
        ext = FILE_EXTENSIONS.get(file_kind, "bin")
        subdir = self.acquired_dir / actual[:2]
        subdir.mkdir(parents=True, exist_ok=True)
        target = (subdir / f"{actual}.{ext}").resolve()
        if not target.is_relative_to(self.acquired_dir):
            raise StorageSecurityError("target path escapes acquired directory")
        rel = target.relative_to(self.root).as_posix()

        if target.exists() and sha256_file(target) == actual:
            return StoredArtifact(
                relative_path=rel,
                absolute_path=target,
                sha256=actual,
                byte_size=len(data),
                reused_existing=True,
            )

        fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", dir=str(subdir))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            if sha256_file(tmp_path) != actual:
                raise StorageSecurityError("checksum mismatch after write")
            tmp_path.replace(target)
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

        return StoredArtifact(
            relative_path=rel,
            absolute_path=target,
            sha256=actual,
            byte_size=len(data),
            reused_existing=False,
        )

    def quarantine(
        self, data: bytes, *, reference_id: str, reason: str, content_type: str | None = None
    ) -> QuarantinedArtifact:
        self.ensure_dirs()
        if not _SAFE_ID_RE.fullmatch(reference_id):
            raise StorageSecurityError("invalid quarantine reference_id")
        actual = sha256_bytes(data)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        target = (self.quarantine_dir / f"{reference_id}_{stamp}_{actual[:12]}.bin").resolve()
        if not target.is_relative_to(self.quarantine_dir):
            raise StorageSecurityError("quarantine path escapes quarantine directory")
        target.write_bytes(data)
        meta_path = target.with_suffix(".meta.json")
        meta_path.write_text(
            json.dumps(
                {
                    "reference_id": reference_id,
                    "sha256": actual,
                    "byte_size": len(data),
                    "reason": reason,
                    "content_type": content_type,
                    "quarantined_at": datetime.now(UTC).isoformat(),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return QuarantinedArtifact(
            relative_path=target.relative_to(self.root).as_posix(),
            absolute_path=target,
            sha256=actual,
            byte_size=len(data),
            reason=reason,
        )

    def read_verified(self, relative_path: str, expected_sha256: str) -> bytes:
        path = self.resolve_acquired(relative_path)
        expected = _validate_sha256(expected_sha256)
        if not path.is_file():
            raise FileNotFoundError(f"artifact missing: {relative_path}")
        actual = sha256_file(path)
        if actual != expected:
            raise StorageSecurityError("stored artifact failed integrity verification")
        return path.read_bytes()

    def verify_integrity(self, relative_path: str, expected_sha256: str) -> bool:
        try:
            path = self.resolve_acquired(relative_path)
            expected = _validate_sha256(expected_sha256)
            return path.is_file() and sha256_file(path) == expected
        except StorageSecurityError:
            return False
