"""Script-based language indicators for English and Bangla.

This is not general language identification. It distinguishes Bangla script
from Latin script and recognises English through common function words. Latin
text that is not recognisably English becomes ``other``; too little text
becomes ``unknown``. Banglish (Bangla written in Latin script) is reported as
English or other: it cannot be told apart reliably by rules.
"""

from __future__ import annotations

import re

from data_pipeline.discovery.models import Label

_BANGLA = re.compile(r"[ঀ-৿]")
_LATIN = re.compile(r"[A-Za-z]")
_WORD = re.compile(r"[a-z]+")
_ENGLISH_WORDS = frozenset(
    {
        "the", "and", "of", "for", "to", "in", "with", "on", "is", "are", "test", "exam",
        "guide", "admission", "university", "question", "sample", "english", "learning",
        "dataset", "reading", "writing", "listening", "speaking", "practice", "notice",
        "students", "results", "how", "what", "your", "about", "official", "information",
    }
)  # fmt: skip
_MIN_LETTERS = 8


def _hint_language(hint: str | None) -> str | None:
    if not hint:
        return None
    code = hint.strip().lower().replace("_", "-").split("-", 1)[0]
    return code if re.fullmatch(r"[a-z]{2,3}", code) else None


def detect_language(text: str, hints: tuple[str, ...] = ()) -> Label:
    bangla = len(_BANGLA.findall(text))
    latin = len(_LATIN.findall(text))
    total = bangla + latin
    hinted = {code for code in (_hint_language(h) for h in hints) if code}
    evidence: list[str] = [f"declared language: {', '.join(sorted(hinted))}"] if hinted else []

    if total >= _MIN_LETTERS:
        bangla_share = bangla / total
        evidence.append(f"script: {bangla} Bangla and {latin} Latin letters")
        if bangla_share >= 0.85:
            return Label(
                "bn", "high" if "bn" in hinted or bangla >= 20 else "medium", tuple(evidence)
            )
        if bangla_share >= 0.15:
            return Label("mixed", "medium", tuple(evidence))
        words = _WORD.findall(text.lower())
        english_hits = sum(1 for w in words if w in _ENGLISH_WORDS)
        if english_hits:
            evidence.append(f"{english_hits} common English words")
            confidence = "high" if english_hits >= 2 or "en" in hinted else "medium"
            return Label("en", confidence, tuple(evidence))
        if "en" in hinted:
            return Label("en", "low", tuple(evidence))
        return Label("other", "low", tuple(evidence))

    # Too little text: rely on declared languages only.
    if hinted == {"bn"}:
        return Label("bn", "low", tuple(evidence))
    if hinted == {"en"}:
        return Label("en", "low", tuple(evidence))
    if {"bn", "en"} <= hinted:
        return Label("mixed", "low", tuple(evidence))
    if hinted:
        return Label("other", "low", tuple(evidence))
    return Label("unknown", "none", ("not enough text",))
