"""Deterministic resource classification (exam, subject, resource type, language).

Rules only: URL patterns, titles, descriptions, keywords, file extensions,
MIME types, adapter hints, source hints and Bangla/English script counts.
Every label carries the evidence that produced it and a coarse confidence
level (low / medium / high), never a fabricated percentage.

Discovered text is treated strictly as data. Nothing in it is executed or
followed. A future AI-assisted classifier must implement :class:`Classifier`
and must not be given authority to approve anything.
"""

from data_pipeline.classification.classifier import (
    ClassificationInput,
    Classifier,
    RuleBasedClassifier,
)
from data_pipeline.classification.language import detect_language

__all__ = ["ClassificationInput", "Classifier", "RuleBasedClassifier", "detect_language"]
