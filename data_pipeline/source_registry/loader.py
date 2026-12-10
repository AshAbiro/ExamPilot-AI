"""Load and validate the source registry, rejecting duplicates."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import yaml
from pydantic import ValidationError

from data_pipeline.acquisition.url_policy import normalize_url
from data_pipeline.source_registry.models import SourceRegistry
from data_pipeline.taxonomy import exam_codes, subject_codes

DEFAULT_REGISTRY_PATH = Path(__file__).with_name("sources.yaml")


class RegistryValidationError(ValueError):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("source registry is invalid:\n  - " + "\n  - ".join(problems))
        self.problems = problems


def parse_registry(raw: object) -> SourceRegistry:
    try:
        registry = SourceRegistry.model_validate(raw)
    except ValidationError as exc:
        problems = [f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()]
        raise RegistryValidationError(problems) from exc

    problems: list[str] = []
    slug_counts = Counter(s.slug for s in registry.sources)
    problems += [f"duplicate slug: {slug}" for slug, n in slug_counts.items() if n > 1]
    url_counts = Counter(normalize_url(s.base_url) for s in registry.sources)
    problems += [f"duplicate base_url: {url}" for url, n in url_counts.items() if n > 1]
    known_exams, known_subjects = exam_codes(), subject_codes()
    for source in registry.sources:
        problems += [
            f"{source.slug}: unknown exam code {code!r} (see data_pipeline/taxonomy/exams.yaml)"
            for code in source.exam_codes
            if code not in known_exams
        ]
        problems += [
            f"{source.slug}: unknown subject code {code!r}"
            for code in source.subject_codes
            if code not in known_subjects
        ]
    if problems:
        raise RegistryValidationError(problems)
    return registry


def load_registry(path: Path = DEFAULT_REGISTRY_PATH) -> SourceRegistry:
    with path.open(encoding="utf-8") as handle:
        raw: object = yaml.safe_load(handle)
    return parse_registry(raw)
