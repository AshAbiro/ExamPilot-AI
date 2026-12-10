"""Controlled vocabularies (exam and subject codes) shared by the registry,
classification and the API. Loaded once and validated strictly."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

_DIR = Path(__file__).resolve().parent
_CODE = r"^[a-z0-9]+(-[a-z0-9]+)*$"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ExamGroup(_Strict):
    code: str = Field(pattern=_CODE, max_length=80)
    name: str
    name_bn: str


class ExamCode(_Strict):
    code: str = Field(pattern=_CODE, max_length=80)
    group: str
    name: str
    aliases: list[str] = Field(default_factory=list[str])


class SubjectCode(_Strict):
    code: str = Field(pattern=_CODE, max_length=80)
    name: str
    name_bn: str
    keywords: list[str] = Field(default_factory=list[str])


class ExamTaxonomy(_Strict):
    schema_version: Literal[1]
    groups: list[ExamGroup]
    exams: list[ExamCode]

    @model_validator(mode="after")
    def _consistent(self) -> ExamTaxonomy:
        groups = {g.code for g in self.groups}
        codes = [e.code for e in self.exams]
        if len(codes) != len(set(codes)):
            raise ValueError("duplicate exam code")
        unknown = sorted({e.group for e in self.exams} - groups)
        if unknown:
            raise ValueError(f"unknown exam groups: {unknown}")
        return self


class SubjectTaxonomy(_Strict):
    schema_version: Literal[1]
    subjects: list[SubjectCode]

    @model_validator(mode="after")
    def _unique(self) -> SubjectTaxonomy:
        codes = [s.code for s in self.subjects]
        if len(codes) != len(set(codes)):
            raise ValueError("duplicate subject code")
        return self


@lru_cache(maxsize=1)
def exam_taxonomy() -> ExamTaxonomy:
    raw: object = yaml.safe_load((_DIR / "exams.yaml").read_text(encoding="utf-8"))
    return ExamTaxonomy.model_validate(raw)


@lru_cache(maxsize=1)
def subject_taxonomy() -> SubjectTaxonomy:
    raw: object = yaml.safe_load((_DIR / "subjects.yaml").read_text(encoding="utf-8"))
    return SubjectTaxonomy.model_validate(raw)


def exam_codes() -> frozenset[str]:
    return frozenset(e.code for e in exam_taxonomy().exams)


def subject_codes() -> frozenset[str]:
    return frozenset(s.code for s in subject_taxonomy().subjects)


def exam_group_of(code: str) -> str | None:
    for exam in exam_taxonomy().exams:
        if exam.code == code:
            return exam.group
    return None
