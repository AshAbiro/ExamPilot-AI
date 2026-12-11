"""Learner accounts, sign-in sessions and learning profiles (Phase 1.9).

Passwords are stored only as scrypt hashes; refresh tokens only as SHA-256
hashes. Deleting a user deletes their sessions and profile (ON DELETE CASCADE).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, str_enum
from app.models.enums import ProficiencyLevel, StudyLanguage, UserRole, UserStatus


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        # Stored lower-cased by the service; the check makes that a database guarantee.
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        CheckConstraint("email ~ '^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$'", name="email_shape"),
        CheckConstraint("length(btrim(display_name)) > 0", name="display_name_present"),
        CheckConstraint("left(password_hash, 7) = 'scrypt$'", name="password_hash_scrypt"),
        CheckConstraint("failed_login_count >= 0", name="failed_login_count_nonnegative"),
    )

    email: Mapped[str] = mapped_column(String(254), unique=True)
    display_name: Mapped[str] = mapped_column(String(80))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[UserRole] = mapped_column(
        str_enum(UserRole, "user_role"), server_default=UserRole.LEARNER.value
    )
    status: Mapped[UserStatus] = mapped_column(
        str_enum(UserStatus, "user_status"), server_default=UserStatus.ACTIVE.value
    )
    failed_login_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    password_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    profile: Mapped[UserProfile | None] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )


class UserSession(UUIDPrimaryKeyMixin, Base):
    """A signed-in device. The refresh token rotates on every use."""

    __tablename__ = "user_sessions"
    __table_args__ = (
        CheckConstraint("refresh_token_hash ~ '^[0-9a-f]{64}$'", name="refresh_token_hash_sha256"),
        CheckConstraint("expires_at > created_at", name="expires_after_created"),
        Index("ix_user_sessions_user_active", "user_id", "revoked_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    refresh_token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # The hash this session's refresh token replaced: presenting it again means the
    # old token was stolen or replayed, so every session of the user is revoked.
    previous_token_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    user_agent: Mapped[str | None] = mapped_column(String(200))


class UserProfile(TimestampMixin, Base):
    """Learning preferences gathered at onboarding; every field is optional and editable."""

    __tablename__ = "user_profiles"
    __table_args__ = (
        CheckConstraint(
            "target_band IS NULL OR (target_band BETWEEN 1 AND 9 AND target_band * 2 = "
            "floor(target_band * 2))",
            name="target_band_half_steps",
        ),
        CheckConstraint(
            "daily_study_minutes IS NULL OR daily_study_minutes BETWEEN 5 AND 600",
            name="daily_study_minutes_range",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    target_exam_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("exams.id", ondelete="SET NULL")
    )
    target_exam_date: Mapped[date | None] = mapped_column(Date)
    target_band: Mapped[Decimal | None] = mapped_column(Numeric(2, 1))
    current_level: Mapped[ProficiencyLevel] = mapped_column(
        str_enum(ProficiencyLevel, "proficiency_level"),
        server_default=ProficiencyLevel.UNKNOWN.value,
    )
    preferred_language: Mapped[StudyLanguage] = mapped_column(
        str_enum(StudyLanguage, "study_language"), server_default=StudyLanguage.EN.value
    )
    daily_study_minutes: Mapped[int | None] = mapped_column(Integer)
    subject_slugs: Mapped[list[str]] = mapped_column(ARRAY(String(80)), server_default=text("'{}'"))
    notify_study_reminders: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    notify_product_updates: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    onboarding_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(back_populates="profile")
