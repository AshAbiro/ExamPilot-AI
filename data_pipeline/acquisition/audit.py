"""Acquisition audit events.

Every outbound request (including blocked ones) produces one event. Phase 1.1
ships an in-memory sink (tests) and a structured-log sink; Phase 1.3 adds a
database sink writing ``resource_acquisitions`` rows.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Protocol

logger = logging.getLogger("data_pipeline.audit")


@dataclass(frozen=True, slots=True)
class AcquisitionAuditEvent:
    action: str  # e.g. "link_check", "download"
    url: str
    outcome: str  # "succeeded" | "failed" | "blocked" | "skipped"
    http_status: int | None = None
    final_url: str | None = None
    error_code: str | None = None
    detail: str | None = None
    occurred_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class AuditSink(Protocol):
    def record(self, event: AcquisitionAuditEvent) -> None: ...


class InMemoryAuditSink:
    def __init__(self) -> None:
        self.events: list[AcquisitionAuditEvent] = []

    def record(self, event: AcquisitionAuditEvent) -> None:
        self.events.append(event)


class LoggingAuditSink:
    def record(self, event: AcquisitionAuditEvent) -> None:
        payload = asdict(event)
        payload["occurred_at"] = event.occurred_at.isoformat()
        logger.info("acquisition_audit %s", payload)
