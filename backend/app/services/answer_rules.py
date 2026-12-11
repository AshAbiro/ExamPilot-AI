"""Answer keys: validate them when content is authored, score responses server-side.

Answer-spec shapes (JSON objects stored in ``questions.answer_spec``):

* multiple_choice      {"correct": ["B"]}                      one option key
* multiple_select      {"correct": ["A", "C"]}                 all-or-nothing
* true_false_not_given {"correct": "not_given"}                true | false | not_given
* yes_no_not_given     {"correct": "yes"}                      yes | no | not_given
* short_answer,
  sentence_completion  {"accepted": ["urban trees"], "max_words": 3}
                       matched case-, space- and punctuation-insensitively
* matching             {"pairs": {"1": "C", "2": "A"}}         item -> option key,
                       partial credit per item
* numeric              {"value": "12.5", "tolerance": "0.05"}  absolute tolerance

Scores are fractions in [0, 1] of the question's points. Nothing here trusts
the client: the app sends a response, the server computes the score.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Final, cast

from app.core.errors import InvalidInputError
from app.models.enums import QuestionType

TFNG: Final = frozenset({"true", "false", "not_given"})
YNNG: Final = frozenset({"yes", "no", "not_given"})
_CHOICE_TYPES: Final = frozenset({QuestionType.MULTIPLE_CHOICE, QuestionType.MULTIPLE_SELECT})
_TEXT_TYPES: Final = frozenset({QuestionType.SHORT_ANSWER, QuestionType.SENTENCE_COMPLETION})
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
_SPACE = re.compile(r"\s+")


def _bad(message: str) -> InvalidInputError:
    return InvalidInputError(f"Invalid answer key: {message}")


def _str_list(value: object, name: str) -> list[str]:
    if not isinstance(value, list) or not value:
        raise _bad(f"'{name}' must be a non-empty list")
    items = cast("list[object]", value)
    if not all(isinstance(v, str) and v.strip() for v in items):
        raise _bad(f"'{name}' must contain non-empty strings")
    return [cast("str", v) for v in items]


def _choice(qt: QuestionType, spec: dict[str, Any], keys: set[str]) -> dict[str, Any]:
    if len(keys) < 2:
        raise _bad("choice questions need at least two options")
    correct = _str_list(spec.get("correct"), "correct")
    if len(set(correct)) != len(correct) or not set(correct) <= keys:
        raise _bad("'correct' must list distinct existing option keys")
    if qt is QuestionType.MULTIPLE_CHOICE and len(correct) != 1:
        raise _bad("multiple_choice has exactly one correct option")
    return {"correct": sorted(correct)}


def _verdict(qt: QuestionType, spec: dict[str, Any], _keys: set[str]) -> dict[str, Any]:
    allowed = TFNG if qt is QuestionType.TRUE_FALSE_NOT_GIVEN else YNNG
    value = spec.get("correct")
    if value not in allowed:
        raise _bad(f"'correct' must be one of {sorted(allowed)}")
    return {"correct": value}


def _text(_qt: QuestionType, spec: dict[str, Any], _keys: set[str]) -> dict[str, Any]:
    accepted = _str_list(spec.get("accepted"), "accepted")
    max_words = spec.get("max_words")
    if max_words is not None and (
        isinstance(max_words, bool) or not isinstance(max_words, int) or not 1 <= max_words <= 20
    ):
        raise _bad("'max_words' must be an integer from 1 to 20")
    if max_words is not None and any(len(a.split()) > max_words for a in accepted):
        raise _bad("an accepted answer is longer than 'max_words'")
    return {"accepted": accepted, "max_words": max_words}


def _matching(_qt: QuestionType, spec: dict[str, Any], keys: set[str]) -> dict[str, Any]:
    pairs = spec.get("pairs")
    if not isinstance(pairs, dict) or not pairs:
        raise _bad("'pairs' must be a non-empty object")
    typed = cast("dict[object, object]", pairs)
    valid = all(isinstance(k, str) and isinstance(v, str) and v in keys for k, v in typed.items())
    if not valid:
        raise _bad("every pair must map an item to an existing option key")
    return {"pairs": {cast("str", k): cast("str", v) for k, v in typed.items()}}


def _numeric(_qt: QuestionType, spec: dict[str, Any], _keys: set[str]) -> dict[str, Any]:
    try:
        value = Decimal(str(spec["value"]))
        tolerance = Decimal(str(spec.get("tolerance", "0")))
    except (KeyError, InvalidOperation) as exc:
        raise _bad("'value' (and optional 'tolerance') must be numbers") from exc
    if tolerance < 0 or not value.is_finite() or not tolerance.is_finite():
        raise _bad("'tolerance' must be >= 0 and both numbers finite")
    return {"value": str(value), "tolerance": str(tolerance)}


_VALIDATORS: Final = {
    QuestionType.MULTIPLE_CHOICE: _choice,
    QuestionType.MULTIPLE_SELECT: _choice,
    QuestionType.TRUE_FALSE_NOT_GIVEN: _verdict,
    QuestionType.YES_NO_NOT_GIVEN: _verdict,
    QuestionType.SHORT_ANSWER: _text,
    QuestionType.SENTENCE_COMPLETION: _text,
    QuestionType.MATCHING: _matching,
    QuestionType.NUMERIC: _numeric,
}


def validate_answer_spec(
    question_type: QuestionType, spec: dict[str, Any], option_keys: Sequence[str]
) -> dict[str, Any]:
    """Check an answer key against its question type and options; return it normalised."""
    return _VALIDATORS[question_type](question_type, spec, set(option_keys))


def normalize_text_answer(value: str) -> str:
    folded = unicodedata.normalize("NFKC", value).casefold()
    return _SPACE.sub(" ", _PUNCT.sub(" ", folded)).strip()


@dataclass(frozen=True, slots=True)
class Score:
    fraction: Decimal  # 0..1
    correct: bool


_ZERO = Score(Decimal(0), False)
_FULL = Score(Decimal(1), True)


def score_response(question_type: QuestionType, spec: dict[str, Any], response: object) -> Score:
    """Score one response. Malformed or missing responses score zero; they never raise."""
    if question_type in _CHOICE_TYPES:
        if not isinstance(response, list):
            return _ZERO
        given = sorted({str(v) for v in cast("list[object]", response)})
        return _FULL if given == spec["correct"] else _ZERO
    if question_type in (QuestionType.TRUE_FALSE_NOT_GIVEN, QuestionType.YES_NO_NOT_GIVEN):
        return _FULL if isinstance(response, str) and response == spec["correct"] else _ZERO
    if question_type in _TEXT_TYPES:
        if not isinstance(response, str) or not response.strip():
            return _ZERO
        answer = normalize_text_answer(response)
        max_words = spec.get("max_words")
        if max_words is not None and len(answer.split()) > max_words:
            return _ZERO  # IELTS-style word limits: over the limit is wrong
        accepted = {normalize_text_answer(a) for a in spec["accepted"]}
        return _FULL if answer in accepted else _ZERO
    if question_type is QuestionType.MATCHING:
        pairs: dict[str, str] = spec["pairs"]
        if not isinstance(response, dict):
            return _ZERO
        given = cast("dict[object, object]", response)
        right = sum(1 for item, key in pairs.items() if given.get(item) == key)
        fraction = Decimal(right) / Decimal(len(pairs))
        return Score(fraction, right == len(pairs))
    if question_type is QuestionType.NUMERIC:
        if isinstance(response, bool) or not isinstance(response, (str, int, float)):
            return _ZERO
        try:
            value = Decimal(str(response).strip())
            ok = value.is_finite() and (
                abs(value - Decimal(spec["value"])) <= Decimal(spec["tolerance"])
            )
        except ArithmeticError:  # malformed, or an exponent too large to compare
            return _ZERO
        return _FULL if ok else _ZERO
    return _ZERO  # pragma: no cover
