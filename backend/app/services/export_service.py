"""Rows for CSV/JSON export of resource metadata.

Two scopes:

* ``public`` - only resources that are publicly visible (approved and cleared
  for public display). Safe to hand to anyone.
* ``inventory`` - every resource record, for internal review work. Still
  metadata only: the export field list (``data_pipeline.export.EXPORT_FIELDS``)
  never includes review notes, HTTP validators, crawl events or content.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.resource import ResourceRecord, Source
from app.services.resource_policy import PUBLIC_DISPLAY_PERMISSIONS, PUBLIC_VISIBLE_STATUSES
from data_pipeline.export import ExportValue

ExportScope = Literal["public", "inventory"]


def resource_rows(
    session: Session, *, scope: ExportScope, source_slug: str | None = None
) -> Iterator[dict[str, ExportValue]]:
    stmt = (
        select(ResourceRecord)
        .join(ResourceRecord.source)
        .options(joinedload(ResourceRecord.source))
        .order_by(Source.slug, ResourceRecord.title, ResourceRecord.id)
    )
    if scope == "public":
        stmt = stmt.where(
            ResourceRecord.verification_status.in_(PUBLIC_VISIBLE_STATUSES),
            ResourceRecord.public_display_status.in_(PUBLIC_DISPLAY_PERMISSIONS),
        )
    if source_slug:
        stmt = stmt.where(Source.slug == source_slug)
    for record in session.scalars(stmt).yield_per(500):
        source = record.source
        yield {
            "resource_id": str(record.id),
            "title": record.title,
            "source_slug": source.slug,
            "source_organization": source.organization,
            "source_authority": source.authority_level.value,
            "resource_url": record.source_url,
            "exam_codes": list(record.exam_codes),
            "subject_codes": list(record.subject_codes),
            "resource_category": record.resource_category.value,
            "language": record.language.value,
            "discovered_at": record.first_seen_at,
            "publication_date": record.publication_date,
            "classification_confidence": record.classification_confidence.value,
            "license_status": record.license_status.value,
            "commercial_use_status": record.commercial_use_status.value,
            "redistribution_status": record.redistribution_status.value,
            "ai_training_status": record.ai_training_status.value,
            "public_display_status": record.public_display_status.value,
            "verification_status": record.verification_status.value,
        }
