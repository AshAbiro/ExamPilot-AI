"""Audit trail of administrative actions on learner accounts and practice content."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Index, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPrimaryKeyMixin


class AdminAuditEvent(UUIDPrimaryKeyMixin, Base):
    """One administrative action. Rows are only ever inserted, never changed."""

    __tablename__ = "admin_audit_events"
    __table_args__ = (
        CheckConstraint("action ~ '^[a-z_]+\\.[a-z_]+$'", name="action_shape"),
        CheckConstraint("jsonb_typeof(detail) = 'object'", name="detail_object"),
        Index("ix_admin_audit_events_at", "at"),
        Index("ix_admin_audit_events_target", "target_type", "target_id"),
    )

    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    actor: Mapped[str] = mapped_column(String(120))
    action: Mapped[str] = mapped_column(String(60))
    target_type: Mapped[str] = mapped_column(String(40))
    target_id: Mapped[str] = mapped_column(String(80))
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
