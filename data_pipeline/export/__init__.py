"""CSV and JSON export of permitted resource metadata.

CSV cells that a spreadsheet would treat as a formula are neutralised (OWASP
"CSV injection"). Files are UTF-8 with a byte-order mark so spreadsheet
programs show Bangla text correctly. Only the listed metadata fields are
written: no credentials, internal URLs, review notes or content.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
from typing import IO

EXPORT_FIELDS: tuple[str, ...] = (
    "resource_id",
    "title",
    "source_slug",
    "source_organization",
    "source_authority",
    "resource_url",
    "exam_codes",
    "subject_codes",
    "resource_category",
    "language",
    "discovered_at",
    "publication_date",
    "classification_confidence",
    "license_status",
    "commercial_use_status",
    "redistribution_status",
    "ai_training_status",
    "public_display_status",
    "verification_status",
)

# Leading characters that make spreadsheet software evaluate a cell. Full-width
# variants are included because some spreadsheet programs normalise them.
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n", "\uff1d", "\uff0b", "\uff0d", "\uff20")

ExportValue = str | int | float | bool | date | datetime | Sequence[str] | None


def neutralize_cell(value: str) -> str:
    """Prefix a single quote when a cell would be interpreted as a formula."""
    return "'" + value if value.startswith(_FORMULA_PREFIXES) else value


def _plain(value: ExportValue) -> str | int | float | bool | list[str] | None:
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, str | int | float | bool) or value is None:
        return value
    return [str(v) for v in value]


def _cell(value: ExportValue) -> str:
    plain = _plain(value)
    if plain is None:
        return ""
    if isinstance(plain, list):
        plain = ";".join(plain)
    return neutralize_cell(str(plain))


def write_csv(rows: Iterable[Mapping[str, ExportValue]], stream: IO[str]) -> int:
    writer = csv.writer(stream, quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    writer.writerow(EXPORT_FIELDS)
    count = 0
    for row in rows:
        writer.writerow([_cell(row.get(name)) for name in EXPORT_FIELDS])
        count += 1
    return count


def write_json(rows: Iterable[Mapping[str, ExportValue]], stream: IO[str]) -> int:
    items = [{name: _plain(row.get(name)) for name in EXPORT_FIELDS} for row in rows]
    json.dump({"fields": list(EXPORT_FIELDS), "items": items}, stream, ensure_ascii=False, indent=2)
    stream.write("\n")
    return len(items)
