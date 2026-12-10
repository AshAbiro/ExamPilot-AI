"""Manual registration and structured CSV/JSON import of resource metadata.

Rows are untrusted input: every field is validated, URLs are normalised and must
belong to the source's domains, sizes are bounded, and nothing is fetched. An
imported row carries metadata only; rights stay unknown until reviewed.
"""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Annotated, Literal, cast
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from data_pipeline.acquisition.url_policy import UrlPolicyError, host_in_domains, normalize_url
from data_pipeline.discovery.models import (
    MAX_DESCRIPTION_LENGTH,
    MAX_KEYWORDS,
    MAX_TITLE_LENGTH,
    DiscoveredItem,
    MethodName,
)
from data_pipeline.discovery.parsers import clean_text

MAX_IMPORT_BYTES = 5 * 1024 * 1024
MAX_IMPORT_ROWS = 5000
ImportFormat = Literal["csv", "json"]

_Code = Annotated[str, Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=80)]


class ImportRow(BaseModel):
    """One resource to register. Unknown columns are rejected."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    url: str = Field(min_length=10, max_length=2000, pattern=r"^https?://")
    title: str = Field(min_length=2, max_length=MAX_TITLE_LENGTH)
    description: str | None = Field(default=None, max_length=MAX_DESCRIPTION_LENGTH)
    resource_type: _Code | None = None
    language: Literal["en", "bn", "mixed", "other", "unknown"] | None = None
    publication_date: date | None = None
    exam_codes: list[_Code] = Field(default_factory=list[str], max_length=20)
    keywords: list[Annotated[str, Field(max_length=80)]] = Field(
        default_factory=list[str], max_length=MAX_KEYWORDS
    )
    declared_license: str | None = Field(default=None, max_length=200)
    external_id: str | None = Field(default=None, max_length=300)

    @field_validator("exam_codes", "keywords", mode="before")
    @classmethod
    def _split(cls, value: object) -> object:
        if isinstance(value, str):
            return [part.strip() for part in value.split(";") if part.strip()]
        return value

    @field_validator(
        "description", "resource_type", "declared_license", "external_id", mode="before"
    )
    @classmethod
    def _blank_is_none(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("language", "publication_date", mode="before")
    @classmethod
    def _blank_optional(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value


class ImportFileError(ValueError):
    """The import file is unusable as a whole."""


@dataclass(frozen=True, slots=True)
class RowProblem:
    row: int
    message: str


@dataclass(slots=True)
class ImportResult:
    items: list[DiscoveredItem] = field(default_factory=list[DiscoveredItem])
    problems: list[RowProblem] = field(default_factory=list[RowProblem])


def _rows(data: bytes, fmt: ImportFormat) -> list[dict[str, object]]:
    if len(data) > MAX_IMPORT_BYTES:
        raise ImportFileError(f"import file exceeds {MAX_IMPORT_BYTES // (1024 * 1024)} MiB")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ImportFileError("import file must be UTF-8") from exc
    if fmt == "csv":
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames or "url" not in reader.fieldnames:
            raise ImportFileError("CSV needs a header row with at least 'url' and 'title'")
        rows: list[dict[str, object]] = []
        for row in reader:
            if None in row:
                raise ImportFileError(f"CSV row {reader.line_num} has more cells than the header")
            rows.append({k: v for k, v in row.items() if k is not None})
            if len(rows) > MAX_IMPORT_ROWS:
                raise ImportFileError(f"import file has more than {MAX_IMPORT_ROWS} rows")
        return rows
    try:
        payload: object = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ImportFileError("import file is not valid JSON") from exc
    items: object = (
        cast(dict[str, object], payload).get("items") if isinstance(payload, dict) else payload
    )
    if not isinstance(items, list):
        raise ImportFileError("JSON import must be a list, or an object with an 'items' list")
    entries = cast(list[object], items)
    if len(entries) > MAX_IMPORT_ROWS:
        raise ImportFileError(f"import file has more than {MAX_IMPORT_ROWS} rows")
    return [
        cast(dict[str, object], entry) if isinstance(entry, dict) else {"_invalid": entry}
        for entry in entries
    ]


def to_item(
    row: ImportRow,
    *,
    source_slug: str,
    domains: Collection[str],
    method: MethodName,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> DiscoveredItem:
    try:
        canonical = normalize_url(row.url)
    except UrlPolicyError as exc:
        raise ValueError(f"invalid URL: {exc}") from exc
    host = urlsplit(canonical).hostname or ""
    if not host_in_domains(host, domains):
        raise ValueError(f"URL host '{host}' does not belong to the source")
    return DiscoveredItem(
        url=row.url,
        canonical_url=canonical,
        source_slug=source_slug,
        method=method,
        discovered_at=now(),
        title=clean_text(row.title, MAX_TITLE_LENGTH),
        description=clean_text(row.description, MAX_DESCRIPTION_LENGTH),
        resource_type_hint=row.resource_type,
        language_hint=row.language,
        publication_date=row.publication_date,
        external_id=row.external_id,
        declared_license=row.declared_license,
        keywords=tuple(row.keywords) + tuple(row.exam_codes),
    )


def parse_import(
    data: bytes,
    fmt: ImportFormat,
    *,
    source_slug: str,
    domains: Collection[str],
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> ImportResult:
    """Validate every row. Invalid rows are reported, never silently dropped."""
    result = ImportResult()
    seen: set[str] = set()
    for index, raw in enumerate(_rows(data, fmt), start=1):
        try:
            row = ImportRow.model_validate(raw)
            item = to_item(
                row, source_slug=source_slug, domains=domains, method="structured_import", now=now
            )
        except ValidationError as exc:
            message = "; ".join(
                f"{'.'.join(str(p) for p in e['loc']) or 'row'}: {e['msg']}" for e in exc.errors()
            )
            result.problems.append(RowProblem(row=index, message=message[:500]))
            continue
        except ValueError as exc:
            result.problems.append(RowProblem(row=index, message=str(exc)[:500]))
            continue
        if item.canonical_url in seen:
            result.problems.append(RowProblem(row=index, message="duplicate URL in this file"))
            continue
        seen.add(item.canonical_url)
        result.items.append(item)
    return result
