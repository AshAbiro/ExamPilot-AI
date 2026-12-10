"""Validation of model output. Model output is untrusted input."""

from __future__ import annotations

import json
import re

from pydantic import BaseModel, ValidationError

from ai_engine.errors import AIErrorCode, AIProviderError

_FENCE = re.compile(r"^\s*```(?:json)?\s*(?P<body>.*?)\s*```\s*$", re.DOTALL)
MAX_STRUCTURED_BYTES = 256 * 1024


def parse_structured[T: BaseModel](raw_text: str, schema: type[T], *, provider: str) -> T:
    """Parse JSON (optionally wrapped in a Markdown code fence) and validate it."""
    if len(raw_text.encode("utf-8")) > MAX_STRUCTURED_BYTES:
        raise AIProviderError(
            AIErrorCode.INVALID_RESPONSE, "structured output too large", provider=provider
        )
    match = _FENCE.match(raw_text)
    body = match.group("body") if match else raw_text.strip()
    try:
        data: object = json.loads(body)
    except json.JSONDecodeError as exc:
        raise AIProviderError(
            AIErrorCode.INVALID_RESPONSE, "output is not valid JSON", provider=provider
        ) from exc
    try:
        return schema.model_validate(data)
    except ValidationError as exc:
        raise AIProviderError(
            AIErrorCode.INVALID_RESPONSE,
            f"output does not match schema {schema.__name__} ({exc.error_count()} errors)",
            provider=provider,
        ) from exc
