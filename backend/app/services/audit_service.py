"""Write and read the administrative audit trail."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.audit import AdminAuditEvent


def record(
    session: Session,
    *,
    actor: str,
    action: str,
    target_type: str,
    target_id: object,
    detail: dict[str, Any] | None = None,
) -> AdminAuditEvent:
    event = AdminAuditEvent(
        at=datetime.now(UTC),  # wall-clock time, so events in one transaction stay ordered
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=str(target_id),
        detail=detail or {},
    )
    session.add(event)
    session.flush()
    return event


def list_events(
    session: Session,
    *,
    offset: int,
    limit: int,
    target_type: str | None = None,
    target_id: str | None = None,
) -> tuple[list[AdminAuditEvent], int]:
    query = select(AdminAuditEvent)
    if target_type is not None:
        query = query.where(AdminAuditEvent.target_type == target_type)
    if target_id is not None:
        query = query.where(AdminAuditEvent.target_id == target_id)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(AdminAuditEvent.at.desc(), AdminAuditEvent.id).offset(offset).limit(limit)
    )
    return list(rows), total
