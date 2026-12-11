"""Usage records for AI tutor explanations (for daily limits and cost tracking).

No conversation text is stored: only who asked, when, about which attempt
item, and what the provider reported for usage.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPrimaryKeyMixin


class TutorRequest(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "tutor_requests"
    __table_args__ = (Index("ix_tutor_requests_user_day", "user_id", "created_at"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    attempt_item_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("attempt_items.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    provider: Mapped[str] = mapped_column(String(60))
    model: Mapped[str] = mapped_column(String(120))
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
