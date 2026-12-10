"""Metadata fingerprints and conservative near-duplicate detection.

Identity of a resource is its canonical URL or its external identifier
(enforced by unique database constraints). Title similarity is only used to
*flag* a possible duplicate for a reviewer; it never merges records. Titles
that differ in any number (years, editions, versions, paper numbers) are
never flagged, so separate versions of syllabuses, papers and circulars stay
separate.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Mapping
from datetime import date
from difflib import SequenceMatcher

_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
_WS = re.compile(r"\s+")
_NUMBER = re.compile(r"\d+")
# Bangla digits (U+09E6 to U+09EF) are numbers too.
_BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

DEFAULT_SIMILARITY_THRESHOLD = 0.92


def normalize_title(title: str) -> str:
    text = unicodedata.normalize("NFKC", title).translate(_BANGLA_DIGITS).casefold()
    text = _PUNCT.sub(" ", text)
    return _WS.sub(" ", text).strip()


def title_fingerprint(title: str | None) -> str | None:
    if not title:
        return None
    normalized = normalize_title(title)
    if not normalized:
        return None
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def metadata_fingerprint(values: Mapping[str, str | int | date | None]) -> str:
    """Stable hash of observed metadata; any change produces a new fingerprint."""
    canonical = json.dumps(
        {k: (v.isoformat() if isinstance(v, date) else v) for k, v in sorted(values.items())},
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def title_similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, normalize_title(a), normalize_title(b), autojunk=False).ratio()


def is_possible_duplicate(
    a: str, b: str, *, threshold: float = DEFAULT_SIMILARITY_THRESHOLD
) -> bool:
    """True when two titles look like the same resource and carry the same numbers."""
    na, nb = normalize_title(a), normalize_title(b)
    if not na or not nb:
        return False
    if _NUMBER.findall(na) != _NUMBER.findall(nb):
        return False  # different year / version / paper number: distinct resources
    return SequenceMatcher(None, na, nb, autojunk=False).ratio() >= threshold
