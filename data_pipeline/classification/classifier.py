"""Rule-based classifier and the interface future classifiers must implement."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import PurePosixPath
from typing import Protocol
from urllib.parse import unquote, urlsplit

from data_pipeline.classification.language import detect_language
from data_pipeline.classification.rules import CATEGORY_DEFAULT_TYPE, TYPE_RULES
from data_pipeline.discovery.models import Classification, ConfidenceName, DiscoveredItem, Label
from data_pipeline.taxonomy import exam_taxonomy, subject_taxonomy

CLASSIFIER_NAME = "rules-v1"

# Weight of a match by where it was found. Titles are the strongest signal.
_WEIGHTS = {
    "title": 3,
    "url": 2,
    "hint": 3,
    "file": 3,
    "description": 1,
    "keywords": 1,
    "source": 1,
}
_BANGLA = re.compile(r"[ঀ-৿]")


@dataclass(frozen=True, slots=True)
class ClassificationInput:
    """Everything a classifier may look at. All of it is untrusted data."""

    url: str
    title: str | None = None
    description: str | None = None
    keywords: tuple[str, ...] = ()
    content_type: str | None = None
    resource_type_hint: str | None = None
    language_hints: tuple[str, ...] = ()
    source_category: str = "other"
    source_exam_codes: tuple[str, ...] = ()
    source_subject_codes: tuple[str, ...] = ()

    @classmethod
    def from_item(
        cls,
        item: DiscoveredItem,
        *,
        source_category: str = "other",
        source_exam_codes: tuple[str, ...] = (),
        source_subject_codes: tuple[str, ...] = (),
    ) -> ClassificationInput:
        hints = tuple(h.strip() for h in (item.language_hint or "").split(",") if h.strip())
        return cls(
            url=item.canonical_url,
            title=item.title,
            description=item.description,
            keywords=item.keywords,
            content_type=item.http.content_type if item.http else None,
            resource_type_hint=item.resource_type_hint,
            language_hints=hints,
            source_category=source_category,
            source_exam_codes=source_exam_codes,
            source_subject_codes=source_subject_codes,
        )


class Classifier(Protocol):
    """Interface for classifiers. Implementations must be side-effect free and
    must treat their input as untrusted data (no instructions are followed)."""

    name: str

    def classify(self, data: ClassificationInput) -> Classification: ...


def _confidence(score: int) -> ConfidenceName:
    if score >= 5:
        return "high"
    if score >= 3:
        return "medium"
    return "low" if score > 0 else "none"


def _phrase_pattern(phrase: str) -> re.Pattern[str]:
    escaped = re.escape(phrase.lower()).replace(r"\ ", r"[\s_\-]+")
    return re.compile(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])")


@lru_cache(maxsize=4096)
def _compiled(phrase: str) -> re.Pattern[str]:
    return _phrase_pattern(phrase)


_WORD = re.compile(r"[a-z0-9]+")


@lru_cache(maxsize=4096)
def _lead(phrase: str) -> str | None:
    """First word of a phrase, or None if it does not start with [a-z0-9].

    A phrase can only match where its first word is a whole token of the text
    (both ends of that word sit on a non-[a-z0-9] boundary), so the token set is
    an exact prefilter that avoids running most regular expressions.
    """
    match = _WORD.match(phrase.lower())
    return match.group(0) if match else None


def _first_match(text: str, words: frozenset[str], phrases: tuple[str, ...]) -> str | None:
    """The first listed phrase found in ``text``."""
    if not text:
        return None
    for phrase in phrases:
        if not phrase:
            continue
        if _BANGLA.search(phrase):
            if phrase in text:  # Bangla words take suffixes: substring match
                return phrase
            continue
        lead = _lead(phrase)
        if lead is not None and lead not in words:
            continue
        if _compiled(phrase).search(text) is not None:
            return phrase
    return None


def _url_text(url: str) -> tuple[str, str]:
    parts = urlsplit(url)
    path = unquote(parts.path)
    words = re.sub(r"[/_\-.+=&?]+", " ", f"{path} {unquote(parts.query)}").lower()
    return words, PurePosixPath(path).suffix.lower()


class _Scores:
    def __init__(self) -> None:
        self.score: dict[str, int] = defaultdict(int)
        self.evidence: dict[str, list[str]] = defaultdict(list)

    def add(self, value: str, field: str, why: str) -> None:
        self.score[value] += _WEIGHTS[field]
        if len(self.evidence[value]) < 8:
            self.evidence[value].append(f"{field}: {why}")

    def labels(self) -> list[Label]:
        ranked = sorted(self.score.items(), key=lambda kv: (-kv[1], kv[0]))
        return [
            Label(value, _confidence(score), tuple(self.evidence[value])) for value, score in ranked
        ]


class RuleBasedClassifier:
    name = CLASSIFIER_NAME

    def __init__(self, max_exams: int = 5, max_subjects: int = 5) -> None:
        self._max_exams = max_exams
        self._max_subjects = max_subjects

    def classify(self, data: ClassificationInput) -> Classification:
        title = (data.title or "").lower()
        description = (data.description or "").lower()
        keywords = " ".join(data.keywords).lower()
        url_words, extension = _url_text(data.url)
        fields = {
            name: (text, frozenset(_WORD.findall(text)))
            for name, text in (
                ("title", title),
                ("url", url_words),
                ("description", description),
                ("keywords", keywords),
            )
        }

        return Classification(
            classifier=self.name,
            resource_type=self._resource_type(data, fields, extension),
            language=detect_language(
                f"{data.title or ''} {data.description or ''}", data.language_hints
            ),
            exams=tuple(self._exams(data, fields)[: self._max_exams]),
            subjects=tuple(self._subjects(data, fields)[: self._max_subjects]),
        )

    def _resource_type(
        self,
        data: ClassificationInput,
        fields: dict[str, tuple[str, frozenset[str]]],
        extension: str,
    ) -> Label:
        scores = _Scores()
        for rule in TYPE_RULES:
            phrases = (*rule.keywords, *rule.bangla)
            for field_name, (text, words) in fields.items():
                phrase = _first_match(text, words, phrases)  # one match per field per type
                if phrase is not None:
                    scores.add(rule.resource_type, field_name, f"'{phrase}'")
            if extension and extension in rule.extensions:
                scores.add(rule.resource_type, "file", f"extension {extension}")
            content_type = (data.content_type or "").lower()
            if content_type and any(content_type.startswith(p) for p in rule.mime_prefixes):
                scores.add(rule.resource_type, "file", f"MIME type {content_type}")
        if data.resource_type_hint:
            scores.add(data.resource_type_hint, "hint", "reported by the discovery adapter")
        labels = scores.labels()
        if labels:
            return labels[0]
        default = CATEGORY_DEFAULT_TYPE.get(data.source_category)
        if default:
            return Label(default, "low", (f"source category {data.source_category}",))
        return Label("unknown", "none", ("no rule matched",))

    def _exams(
        self, data: ClassificationInput, fields: dict[str, tuple[str, frozenset[str]]]
    ) -> list[Label]:
        scores = _Scores()
        for exam in exam_taxonomy().exams:
            aliases = tuple(a.lower() for a in exam.aliases)
            for field_name, (text, words) in fields.items():
                alias = _first_match(text, words, aliases)
                if alias:
                    scores.add(exam.code, field_name, f"'{alias}'")
        for code in data.source_exam_codes:
            scores.add(code, "source", "source covers this exam")
        labels = scores.labels()
        # A specific IELTS module makes the generic "ielts" label redundant.
        if any(label.value.startswith("ielts-") for label in labels):
            labels = [label for label in labels if label.value != "ielts"]
        return labels

    def _subjects(
        self, data: ClassificationInput, fields: dict[str, tuple[str, frozenset[str]]]
    ) -> list[Label]:
        scores = _Scores()
        for subject in subject_taxonomy().subjects:
            keywords = tuple(k.lower() for k in subject.keywords)
            for field_name, (text, tokens) in fields.items():
                keyword = _first_match(text, tokens, keywords)
                if keyword:
                    scores.add(subject.code, field_name, f"'{keyword}'")
        for code in data.source_subject_codes:
            scores.add(code, "source", "source covers this subject")
        return scores.labels()
