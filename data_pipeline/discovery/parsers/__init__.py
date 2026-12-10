"""Parsers for discovered documents. Input is untrusted; output is bounded."""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser

_WS = re.compile(r"\s+")
_ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")


def clean_text(value: str | None, max_length: int) -> str | None:
    """Collapse whitespace, drop control characters and cap the length."""
    if value is None:
        return None
    text = "".join(ch for ch in value if ch in "\t\n " or unicodedata.category(ch)[0] != "C")
    text = _WS.sub(" ", text).strip()
    if not text:
        return None
    return text if len(text) <= max_length else text[: max_length - 1].rstrip() + "…"


class _TextOnly(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style"):
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip and sum(len(p) for p in self.parts) < 20_000:
            self.parts.append(data)


def html_to_text(fragment: str | None, max_length: int) -> str | None:
    """Plain text of an HTML fragment (feed summaries). Markup is discarded."""
    if not fragment:
        return None
    parser = _TextOnly()
    parser.feed(fragment[:100_000])
    parser.close()
    return clean_text(" ".join(parser.parts), max_length)


def parse_date(value: str | None) -> date | None:
    """ISO 8601 or RFC 822 date; ``None`` when absent or unparsable (never guessed)."""
    if not value:
        return None
    value = value.strip()
    match = _ISO_DATE.match(value)
    if match:
        try:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return None
    try:
        parsed: datetime = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC)
    return parsed.date()
