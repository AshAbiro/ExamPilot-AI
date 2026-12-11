"""Acquisition limits: timeouts, size caps, redirects, retries and politeness.

Phase 1.1 defines and validates these limits; Phase 1.3 (resource acquisition)
enforces them when downloading. Defaults are deliberately conservative.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from data_pipeline.validators.file_types import FileKind

DEFAULT_USER_AGENT = "ExamPilotAI-ResourceBot/0.1 (+registry verification; respects robots.txt)"

DEFAULT_ACQUISITION_KINDS: frozenset[FileKind] = frozenset(
    {
        FileKind.PDF,
        FileKind.TEXT,
        FileKind.MARKDOWN,
        FileKind.HTML,
        FileKind.CSV,
        FileKind.JSON,
        FileKind.DOCX,
        FileKind.MP3,
        FileKind.WAV,
        FileKind.PNG,
        FileKind.JPEG,
        FileKind.GIF,
        FileKind.WEBP,
    }
)


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    max_attempts: int = 3
    base_delay_seconds: float = 1.0
    max_delay_seconds: float = 30.0
    retry_on_status: frozenset[int] = frozenset({429, 502, 503, 504})

    def __post_init__(self) -> None:
        if not 1 <= self.max_attempts <= 10:
            raise ValueError("max_attempts must be between 1 and 10")
        if self.base_delay_seconds < 0 or self.max_delay_seconds < self.base_delay_seconds:
            raise ValueError("invalid retry delays")

    def delay_for(self, attempt: int) -> float:
        """Exponential backoff for the given 1-based attempt that just failed."""
        return min(self.max_delay_seconds, self.base_delay_seconds * (2 ** (attempt - 1)))


@dataclass(frozen=True, slots=True)
class AcquisitionPolicy:
    connect_timeout_seconds: float = 5.0
    read_timeout_seconds: float = 20.0
    max_bytes: int = 25 * 1024 * 1024
    max_uncompressed_bytes: int = 50 * 1024 * 1024
    max_redirects: int = 3
    max_retry_after_seconds: float = 120.0
    min_seconds_between_requests_per_host: float = 2.0
    allowed_file_kinds: frozenset[FileKind] = DEFAULT_ACQUISITION_KINDS
    user_agent: str = DEFAULT_USER_AGENT
    respect_robots_txt: bool = True
    retry: RetryPolicy = field(default_factory=RetryPolicy)

    def __post_init__(self) -> None:
        if not 0 < self.connect_timeout_seconds <= 60:
            raise ValueError("connect timeout must be in (0, 60] seconds")
        if not 0 < self.read_timeout_seconds <= 300:
            raise ValueError("read timeout must be in (0, 300] seconds")
        if not 0 < self.max_bytes <= 500 * 1024 * 1024:
            raise ValueError("max_bytes must be in (0, 500 MiB]")
        if not 0 < self.max_uncompressed_bytes <= 500 * 1024 * 1024:
            raise ValueError("max_uncompressed_bytes must be in (0, 500 MiB]")
        if not 0 <= self.max_redirects <= 10:
            raise ValueError("max_redirects must be in [0, 10]")
        if self.min_seconds_between_requests_per_host < 1.0:
            raise ValueError("politeness delay must be at least 1 second per host")
        if not self.respect_robots_txt:
            raise ValueError("robots.txt must be respected")
