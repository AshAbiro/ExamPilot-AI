"""Metadata from public APIs: GitHub repositories and Hugging Face datasets.

A declared licence is recorded as *declared*, never as verified: a dataset's
licence field does not establish rights to every item it contains.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, cast

from data_pipeline.discovery.models import MAX_DESCRIPTION_LENGTH, MAX_KEYWORDS, MAX_TITLE_LENGTH
from data_pipeline.discovery.parsers import clean_text


class ApiParseError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ApiResourceMetadata:
    external_id: str
    url: str
    title: str
    description: str | None
    declared_license: str | None
    updated: str | None
    keywords: tuple[str, ...]
    language_codes: tuple[str, ...]
    access_note: str | None


def _object(value: object, what: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ApiParseError(f"{what} is not a JSON object")
    return cast(dict[str, Any], value)


def _str(value: object) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _strings(value: object, limit: int) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    items = cast(list[object], value)
    return tuple(v[:80] for v in items if isinstance(v, str))[:limit]


def parse_github_repository(payload: object) -> ApiResourceMetadata:
    data = _object(payload, "GitHub repository")
    full_name = _str(data.get("full_name"))
    html_url = _str(data.get("html_url"))
    if not full_name or not html_url or not html_url.startswith("https://github.com/"):
        raise ApiParseError("GitHub repository payload lacks full_name/html_url")
    license_obj = data.get("license")
    declared: str | None = None
    if isinstance(license_obj, dict):
        lic = cast(dict[str, Any], license_obj)
        spdx = _str(lic.get("spdx_id"))
        declared = spdx if spdx and spdx != "NOASSERTION" else _str(lic.get("name"))
    notes: list[str] = []
    if data.get("archived") is True:
        notes.append("repository is archived")
    if data.get("fork") is True:
        notes.append("repository is a fork")
    return ApiResourceMetadata(
        external_id=f"github:{full_name.lower()}",
        url=html_url,
        title=clean_text(full_name, MAX_TITLE_LENGTH) or full_name,
        description=clean_text(_str(data.get("description")), MAX_DESCRIPTION_LENGTH),
        declared_license=declared[:200] if declared else None,
        updated=_str(data.get("pushed_at")) or _str(data.get("updated_at")),
        keywords=_strings(data.get("topics"), MAX_KEYWORDS),
        language_codes=(),
        access_note="; ".join(notes) or None,
    )


def parse_huggingface_dataset(payload: object, dataset_id: str) -> ApiResourceMetadata:
    data = _object(payload, "Hugging Face dataset")
    identifier = _str(data.get("id")) or dataset_id
    if data.get("private") is True or data.get("disabled") is True:
        raise ApiParseError("dataset is private or disabled")
    card_obj = data.get("cardData")
    card: dict[str, Any] = cast(dict[str, Any], card_obj) if isinstance(card_obj, dict) else {}
    tags = _strings(data.get("tags"), 200)
    declared: str | None = None
    raw_license = card.get("license")
    if isinstance(raw_license, str):
        declared = raw_license
    elif isinstance(raw_license, list):
        declared = ", ".join(_strings(cast(list[object], raw_license), 5)) or None
    if declared is None:
        declared = next((t.split(":", 1)[1] for t in tags if t.startswith("license:")), None)
    languages = tuple(t.split(":", 1)[1] for t in tags if t.startswith("language:"))[:10]
    keywords = tuple(
        t.split(":", 1)[1] for t in tags if t.startswith(("task_categories:", "task_ids:"))
    )[:MAX_KEYWORDS]
    gated = data.get("gated")
    access_note = (
        "gated dataset: access requires accepting conditions on Hugging Face"
        if gated not in (None, False)
        else None
    )
    title = _str(card.get("pretty_name")) or identifier
    description = _str(data.get("description"))
    return ApiResourceMetadata(
        external_id=f"huggingface:{identifier.lower()}",
        url=f"https://huggingface.co/datasets/{identifier}",
        title=clean_text(title, MAX_TITLE_LENGTH) or identifier,
        description=clean_text(description, MAX_DESCRIPTION_LENGTH),
        declared_license=declared[:200] if declared else None,
        updated=_str(data.get("lastModified")),
        keywords=keywords,
        language_codes=languages,
        access_note=access_note,
    )
