"""Request and response bodies for learner accounts."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import ProficiencyLevel, StudyLanguage

Password = Annotated[str, Field(min_length=1, max_length=256)]


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)
    password: Password
    display_name: str = Field(min_length=1, max_length=80)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=1, max_length=254)
    password: Password


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refresh_token: str = Field(min_length=10, max_length=200)


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: Password
    new_password: Password


class DeleteAccountRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: Password
    confirm: bool = Field(description="Must be true: deletion is permanent.")


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    display_name: str
    role: str
    created_at: datetime


class TokenResponse(BaseModel):
    token_type: str = "bearer"  # noqa: S105 - OAuth token type label, not a secret
    access_token: str
    access_expires_at: datetime
    refresh_token: str
    refresh_expires_at: datetime
    user: UserOut


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    target_exam_slug: str | None
    target_exam_date: date | None
    target_band: Decimal | None
    current_level: ProficiencyLevel
    preferred_language: StudyLanguage
    daily_study_minutes: int | None
    subject_slugs: list[str]
    notify_study_reminders: bool
    notify_product_updates: bool
    onboarding_completed_at: datetime | None


class MeResponse(BaseModel):
    user: UserOut
    profile: ProfileOut


class ProfileUpdate(BaseModel):
    """Partial update: only the fields sent are changed; send null to clear."""

    model_config = ConfigDict(extra="forbid")

    target_exam_slug: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9-]{0,79}$")
    target_exam_date: date | None = None
    target_band: Decimal | None = Field(default=None, ge=1, le=9)
    current_level: ProficiencyLevel | None = None
    preferred_language: StudyLanguage | None = None
    daily_study_minutes: int | None = Field(default=None, ge=5, le=600)
    subject_slugs: list[Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{0,79}$")]] | None = Field(
        default=None, max_length=30
    )
    notify_study_reminders: bool | None = None
    notify_product_updates: bool | None = None
    complete_onboarding: bool | None = None
    display_name: str | None = Field(default=None, min_length=1, max_length=80)

    @field_validator("target_band")
    @classmethod
    def _half_steps(cls, value: Decimal | None) -> Decimal | None:
        if value is not None and (value * 2) % 1 != 0:
            raise ValueError("target band must be a whole or half band (e.g. 6.5)")
        return value


class AccountExport(BaseModel):
    """Everything stored about the signed-in learner (data portability)."""

    exported_at: datetime
    user: UserOut
    profile: ProfileOut
    sessions: list[dict[str, Any]]
    attempts: list[dict[str, Any]] = []
    writing: list[dict[str, Any]] = []
    tutor_usage: list[dict[str, Any]] = []
