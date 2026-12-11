"""Unicode normalization, Bangla/English cleanup, and script metrics (Phase 1.4)."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MULTI_SPACE_RE = re.compile(r"[ \t\u00a0]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
_BANGLA_CHAR_RE = re.compile(r"[\u0980-\u09FF]")
_LATIN_CHAR_RE = re.compile(r"[A-Za-z]")
_BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

# Legacy Bangla decomposed sequences that NFC normalizes when properly ordered.
_BANGLA_FIXES: tuple[tuple[str, str], ...] = (
    ("\u09af\u09bc", "\u09df"),  # য়
    ("\u09a1\u09bc", "\u09dc"),  # ড়
    ("\u09a2\u09bc", "\u09dd"),  # ঢ়
    ("\u09ac\u09bc", "\u09ac\u09bc"),  # keep explicit
    ("\u200c\u200c", "\u200c"),  # collapse duplicate ZWNJ
    ("\u200d\u200d", "\u200d"),  # collapse duplicate ZWJ
)


@dataclass(frozen=True, slots=True)
class NormalizedText:
    text: str
    word_count: int
    char_count: int
    bangla_chars: int
    latin_chars: int
    bangla_ratio: float
    alpha_ratio: float
    content_checksum: str


def normalize_bangla_digits(text: str) -> str:
    return text.translate(_BANGLA_DIGITS)


def normalize_text(raw: str) -> str:
    """Normalize Unicode (NFC), newlines, control characters, and Bangla sequences."""
    text = raw.lstrip("\ufeff")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL_RE.sub("", text)
    text = unicodedata.normalize("NFC", text)
    for bad, good in _BANGLA_FIXES:
        text = text.replace(bad, good)
    lines = [_MULTI_SPACE_RE.sub(" ", line).strip() for line in text.split("\n")]
    joined = "\n".join(lines)
    joined = _MULTI_NEWLINE_RE.sub("\n\n", joined)
    return joined.strip()


def analyze_text(raw: str) -> NormalizedText:
    cleaned = normalize_text(raw)
    words = [w for w in re.split(r"\s+", cleaned) if w]
    bangla_chars = len(_BANGLA_CHAR_RE.findall(cleaned))
    latin_chars = len(_LATIN_CHAR_RE.findall(cleaned))
    script_total = bangla_chars + latin_chars
    bangla_ratio = round(bangla_chars / script_total, 4) if script_total else 0.0
    non_space = len(re.sub(r"\s+", "", cleaned))
    alpha_count = sum(1 for ch in cleaned if ch.isalpha())
    alpha_ratio = round(alpha_count / non_space, 4) if non_space else 0.0
    checksum = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()
    return NormalizedText(
        text=cleaned,
        word_count=len(words),
        char_count=len(cleaned),
        bangla_chars=bangla_chars,
        latin_chars=latin_chars,
        bangla_ratio=bangla_ratio,
        alpha_ratio=alpha_ratio,
        content_checksum=checksum,
    )
