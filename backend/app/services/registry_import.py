"""Idempotent import of the exam registry, licences, source registry and seed resources.

Re-running an import updates descriptive metadata but never overrides curated
review state: source ``review_status``/``acquisition_allowed`` and every rights or
review field of an existing resource record are left untouched.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.enums import (
    AvailabilityStatus,
    ContentLanguage,
    CrawlPolicy,
    DiscoveryFrequency,
    ExamCategory,
    LicenseCategory,
    LinkCheckStatus,
    MetadataVerificationStatus,
    PermissionStatus,
    RecordOrigin,
    ResourceCategory,
    SourceAuthority,
    SourceCategory,
    SourceType,
)
from app.models.exam import Exam, ExamSection, ExamVersion, Subject
from app.models.resource import ResourceLicense, ResourceRecord, Source
from app.schemas.exam import SourceReference
from data_pipeline.acquisition.url_policy import normalize_url
from data_pipeline.source_registry.loader import DEFAULT_REGISTRY_PATH, load_registry
from data_pipeline.source_registry.models import SourceEntry

SEED_DIR = Path(__file__).resolve().parents[1] / "seed"


class SeedFileError(ValueError):
    pass


# Seed file schemas
class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SubjectSeed(_Strict):
    slug: str
    name: str
    name_bn: str | None = None
    description: str | None = None


class SectionSeed(_Strict):
    slug: str
    name: str
    position: int = Field(ge=1)
    duration_minutes: int | None = Field(default=None, gt=0)
    duration_notes: str | None = None
    question_count: int | None = Field(default=None, gt=0)
    description: str | None = None
    verification_status: MetadataVerificationStatus = MetadataVerificationStatus.UNVERIFIED
    source_url: str | None = Field(default=None, pattern=r"^https://")


class VersionSeed(_Strict):
    version_label: str
    is_current: bool = False
    effective_from: date | None = None
    effective_to: date | None = None
    verification_status: MetadataVerificationStatus = MetadataVerificationStatus.UNVERIFIED
    source_url: str | None = Field(default=None, pattern=r"^https://")
    notes: str | None = None
    sections: list[SectionSeed] = Field(default_factory=list[SectionSeed])


class ExamSeed(_Strict):
    slug: str
    name: str
    short_name: str | None = None
    family: str
    provider_name: str
    official_website: str = Field(pattern=r"^https?://")
    category: ExamCategory
    supported_languages: list[str] = Field(default_factory=list[str])
    description: str | None = None
    verification_status: MetadataVerificationStatus = MetadataVerificationStatus.UNVERIFIED
    verification_notes: str | None = None
    availability_status: AvailabilityStatus = AvailabilityStatus.PLANNED
    subjects: list[str] = Field(default_factory=list[str])
    source_references: list[SourceReference] = Field(default_factory=list[SourceReference])
    versions: list[VersionSeed] = Field(default_factory=list[VersionSeed])


class ExamRegistryFile(_Strict):
    schema_version: Literal[1]
    subjects: list[SubjectSeed]
    exams: list[ExamSeed]


class LicenseSeed(_Strict):
    identifier: str
    name: str
    category: LicenseCategory
    url: str | None = None
    commercial_use: PermissionStatus = PermissionStatus.UNKNOWN
    redistribution: PermissionStatus = PermissionStatus.UNKNOWN
    ai_training: PermissionStatus = PermissionStatus.UNKNOWN
    requires_attribution: bool = False
    notes: str | None = None


class LicenseFile(_Strict):
    schema_version: Literal[1]
    licenses: list[LicenseSeed]


class ResourceSeed(_Strict):
    title: str
    source: str
    source_url: str = Field(pattern=r"^https?://")
    resource_category: ResourceCategory
    exam: str | None = None
    subject: str | None = None
    language: ContentLanguage
    publication_date: date | None = None
    retrieval_date: date | None = None
    license: str = "UNKNOWN"
    curriculum_version: str | None = None


class ResourceFile(_Strict):
    schema_version: Literal[1]
    resources: list[ResourceSeed]


def _load_yaml[M: BaseModel](path: Path, model: type[M]) -> M:
    with path.open(encoding="utf-8") as handle:
        raw: object = yaml.safe_load(handle)
    try:
        return model.model_validate(raw)
    except ValidationError as exc:
        raise SeedFileError(f"{path.name} is invalid: {exc}") from exc


# Report
@dataclass
class ImportReport:
    created: dict[str, int] = field(default_factory=dict[str, int])
    updated: dict[str, int] = field(default_factory=dict[str, int])
    unchanged: dict[str, int] = field(default_factory=dict[str, int])

    def count(self, kind: str, outcome: Literal["created", "updated", "unchanged"]) -> None:
        bucket: dict[str, int] = getattr(self, outcome)
        bucket[kind] = bucket.get(kind, 0) + 1

    def summary(self) -> str:
        kinds = sorted({*self.created, *self.updated, *self.unchanged})
        return ", ".join(
            f"{k}: +{self.created.get(k, 0)} ~{self.updated.get(k, 0)} ={self.unchanged.get(k, 0)}"
            for k in kinds
        )


def _apply(obj: object, values: dict[str, Any]) -> bool:
    changed = False
    for key, value in values.items():
        if getattr(obj, key) != value:
            setattr(obj, key, value)
            changed = True
    return changed


# Importers
def import_licenses(session: Session, path: Path, report: ImportReport) -> None:
    data = _load_yaml(path, LicenseFile)
    for seed in data.licenses:
        values = seed.model_dump()
        existing = session.scalars(
            select(ResourceLicense).where(ResourceLicense.identifier == seed.identifier)
        ).one_or_none()
        if existing is None:
            session.add(ResourceLicense(**values))
            report.count("licenses", "created")
        else:
            report.count("licenses", "updated" if _apply(existing, values) else "unchanged")
    session.flush()


def import_exam_registry(session: Session, path: Path, report: ImportReport) -> None:
    data = _load_yaml(path, ExamRegistryFile)
    subjects: dict[str, Subject] = {}
    for seed in data.subjects:
        subject = session.scalars(select(Subject).where(Subject.slug == seed.slug)).one_or_none()
        if subject is None:
            subject = Subject(**seed.model_dump())
            session.add(subject)
            report.count("subjects", "created")
        else:
            report.count(
                "subjects", "updated" if _apply(subject, seed.model_dump()) else "unchanged"
            )
        subjects[seed.slug] = subject
    session.flush()

    for seed in data.exams:
        unknown = [s for s in seed.subjects if s not in subjects]
        if unknown:
            raise SeedFileError(f"exam {seed.slug} references unknown subjects: {unknown}")
        values = seed.model_dump(exclude={"subjects", "versions", "source_references"})
        values["source_references"] = [r.model_dump(mode="json") for r in seed.source_references]
        values["record_origin"] = RecordOrigin.DEVELOPMENT_SEED
        exam = session.scalars(select(Exam).where(Exam.slug == seed.slug)).one_or_none()
        created = exam is None
        if exam is None:
            exam = Exam(**values)
            session.add(exam)
            changed = True
        else:
            changed = _apply(exam, values)
        wanted_subjects = [subjects[s] for s in seed.subjects]
        if {s.slug for s in exam.subjects} != set(seed.subjects):
            exam.subjects = wanted_subjects
            changed = True
        session.flush()
        changed = _import_versions(session, exam, seed.versions) or changed
        report.count("exams", "created" if created else ("updated" if changed else "unchanged"))
    session.flush()


def _import_versions(session: Session, exam: Exam, seeds: list[VersionSeed]) -> bool:
    if sum(v.is_current for v in seeds) > 1:
        raise SeedFileError(f"exam {exam.slug} has more than one current version")
    changed = False
    current_label = next((v.version_label for v in seeds if v.is_current), None)
    if current_label is not None:
        # Clear any *other* current version first so the one-current-version unique
        # index is never violated mid-transaction.
        result = session.execute(
            update(ExamVersion)
            .where(
                ExamVersion.exam_id == exam.id,
                ExamVersion.is_current.is_(True),
                ExamVersion.version_label != current_label,
            )
            .values(is_current=False)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount:  # pyright: ignore[reportAttributeAccessIssue]
            changed = True
        session.flush()
        session.expire(exam, ["versions"])
    for seed in seeds:
        version = next((v for v in exam.versions if v.version_label == seed.version_label), None)
        values = seed.model_dump(exclude={"sections"})
        if version is None:
            version = ExamVersion(exam_id=exam.id, **values)
            session.add(version)
            changed = True
        else:
            changed = _apply(version, values) or changed
        session.flush()
        wanted = {s.slug: s for s in seed.sections}
        for section in list(version.sections):
            if section.slug not in wanted:
                session.delete(section)
                changed = True
        session.flush()
        existing = {s.slug: s for s in version.sections}
        for slug, section_seed in wanted.items():
            section_values = section_seed.model_dump()
            if slug in existing:
                changed = _apply(existing[slug], section_values) or changed
            else:
                session.add(ExamSection(exam_version_id=version.id, **section_values))
                changed = True
        session.flush()
    return changed


# Registry fields that describe *how* a source may be discovered. They are only
# applied while discovery is disabled, so a re-import can never change the
# configuration of a source an operator is actively running.
_DISCOVERY_FIELDS = (
    "approved_domains",
    "crawl_policy",
    "discovery_methods",
    "discovery_config",
    "discovery_frequency",
)


def _source_values(entry: SourceEntry) -> dict[str, Any]:
    methods = entry.discovery.methods if entry.discovery else []
    return {
        "name": entry.name,
        "organization": entry.organization,
        "base_url": normalize_url(entry.base_url),
        "source_type": SourceType(entry.source_type),
        "is_potential_licensing_partner": entry.is_potential_licensing_partner,
        "country": entry.country,
        "languages": list(entry.languages),
        "terms_url": entry.terms_url,
        "licensing_notes": entry.licensing_notes,
        "notes": entry.notes,
        "category": SourceCategory(entry.category),
        "authority_level": SourceAuthority(entry.authority),
        "exam_codes": list(entry.exam_codes),
        "subject_codes": list(entry.subject_codes),
        "geographic_relevance": list(entry.geographic_relevance),
        "description": entry.description,
        "licensing_url": entry.licensing_url,
        "approved_domains": list(entry.approved_domains),
        "crawl_policy": CrawlPolicy(entry.crawl_policy),
        "discovery_methods": [m.type for m in methods],
        "discovery_config": entry.discovery.model_dump(mode="json") if entry.discovery else {},
        "discovery_frequency": DiscoveryFrequency(entry.discovery_frequency),
    }


def import_sources(
    session: Session,
    report: ImportReport,
    path: Path = DEFAULT_REGISTRY_PATH,
    link_report: Path | None = None,
) -> None:
    """Create or update sources from the registry.

    Never sets review state, rights, ``acquisition_allowed`` or
    ``discovery_enabled``: new sources get the safe model defaults and existing
    sources keep whatever reviewers and operators decided.
    """
    registry = load_registry(path)
    link_results: dict[str, dict[str, Any]] = {}
    if link_report is not None:
        entries: list[dict[str, Any]] = json.loads(link_report.read_text(encoding="utf-8"))
        link_results = {str(e["slug"]): e for e in entries}
    for entry in registry.sources:
        values = _source_values(entry)
        values["record_origin"] = RecordOrigin.DEVELOPMENT_SEED
        if entry.slug in link_results:
            result = link_results[entry.slug]
            values["link_check_status"] = LinkCheckStatus(result["status"])
            values["link_last_checked_at"] = datetime.fromisoformat(result["checked_at"])
            final_url = result.get("final_url")
            if isinstance(final_url, str) and final_url.startswith("https://"):
                values["canonical_url"] = normalize_url(final_url)[:500]
        source = session.scalars(select(Source).where(Source.slug == entry.slug)).one_or_none()
        if source is None:
            # New sources start discovered, unapproved, with unknown rights and
            # discovery disabled (model defaults).
            session.add(Source(slug=entry.slug, **values))
            report.count("sources", "created")
            continue
        if source.discovery_enabled:
            for name in _DISCOVERY_FIELDS:
                values.pop(name)
        report.count("sources", "updated" if _apply(source, values) else "unchanged")
    session.flush()


def import_resources(session: Session, path: Path, report: ImportReport) -> None:
    data = _load_yaml(path, ResourceFile)
    for seed in data.resources:
        url = normalize_url(seed.source_url)
        if session.scalars(
            select(ResourceRecord.id).where(ResourceRecord.source_url == url)
        ).first():
            report.count("resources", "unchanged")  # never override reviewed state
            continue
        source = session.scalars(select(Source).where(Source.slug == seed.source)).one_or_none()
        license_ = session.scalars(
            select(ResourceLicense).where(ResourceLicense.identifier == seed.license)
        ).one_or_none()
        if source is None or license_ is None:
            raise SeedFileError(f"resource {seed.title!r} references unknown source/license")
        exam = (
            session.scalars(select(Exam).where(Exam.slug == seed.exam)).one_or_none()
            if seed.exam
            else None
        )
        subject = (
            session.scalars(select(Subject).where(Subject.slug == seed.subject)).one_or_none()
            if seed.subject
            else None
        )
        if (seed.exam and exam is None) or (seed.subject and subject is None):
            raise SeedFileError(f"resource {seed.title!r} references unknown exam/subject")
        session.add(
            ResourceRecord(
                title=seed.title,
                source_id=source.id,
                source_url=url,
                resource_category=seed.resource_category,
                exam_id=exam.id if exam else None,
                subject_id=subject.id if subject else None,
                language=seed.language,
                publication_date=seed.publication_date,
                retrieval_date=seed.retrieval_date,
                license_id=license_.id,
                curriculum_version=seed.curriculum_version,
                record_origin=RecordOrigin.DEVELOPMENT_SEED,
                # Rights/review fields intentionally rely on safe model defaults
                # (unknown / discovered / not_acquired).
            )
        )
        report.count("resources", "created")
    session.flush()


def seed_development_data(session: Session, link_report: Path | None = None) -> ImportReport:
    report = ImportReport()
    import_licenses(session, SEED_DIR / "licenses.yaml", report)
    import_exam_registry(session, SEED_DIR / "exam_registry.yaml", report)
    import_sources(session, report, link_report=link_report)
    import_resources(session, SEED_DIR / "resources.yaml", report)
    return report
