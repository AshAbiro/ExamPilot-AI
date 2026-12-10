"""Schema for ``sources.yaml``. Validation is strict: unknown keys are errors."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SourceTypeLiteral = Literal[
    "official_exam_provider",
    "educational_institution",
    "government_organization",
    "research_dataset_repository",
    "open_educational_resource",
    "commercial_educational_provider",
    "other",
]
_SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


class SourceEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    slug: str = Field(min_length=2, max_length=80)
    name: str = Field(min_length=2, max_length=200)
    organization: str = Field(min_length=2, max_length=300)
    base_url: str = Field(pattern=r"^https://", max_length=500)
    source_type: SourceTypeLiteral
    is_potential_licensing_partner: bool = False
    country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    languages: list[str] = Field(default_factory=list[str])
    terms_url: str | None = Field(default=None, pattern=r"^https://")
    licensing_notes: str = Field(min_length=1)
    notes: str | None = None

    @field_validator("slug")
    @classmethod
    def _slug_format(cls, value: str) -> str:
        if not _SLUG.fullmatch(value):
            raise ValueError("slug must be lowercase words separated by hyphens")
        return value

    @field_validator("languages")
    @classmethod
    def _language_codes(cls, value: list[str]) -> list[str]:
        for code in value:
            if not re.fullmatch(r"[a-z]{2,3}", code):
                raise ValueError(f"invalid ISO 639 language code: {code!r}")
        return value


class SourceRegistry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1]
    # Registry entries are discovered candidates; none is approved for acquisition here.
    sources: list[SourceEntry] = Field(min_length=1)
