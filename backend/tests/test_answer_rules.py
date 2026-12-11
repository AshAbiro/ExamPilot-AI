"""Answer keys are validated when authored; responses are scored on the server."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from app.core.errors import InvalidInputError
from app.models.enums import QuestionType
from app.services.answer_rules import normalize_text_answer, score_response, validate_answer_spec

QT = QuestionType
ABCD = ["A", "B", "C", "D"]


@pytest.mark.parametrize(
    ("question_type", "spec", "keys", "expected"),
    [
        (QT.MULTIPLE_CHOICE, {"correct": ["B"]}, ABCD, {"correct": ["B"]}),
        (QT.MULTIPLE_SELECT, {"correct": ["C", "A"]}, ABCD, {"correct": ["A", "C"]}),
        (QT.TRUE_FALSE_NOT_GIVEN, {"correct": "not_given"}, [], {"correct": "not_given"}),
        (QT.YES_NO_NOT_GIVEN, {"correct": "no"}, [], {"correct": "no"}),
        (
            QT.SHORT_ANSWER,
            {"accepted": ["urban trees"], "max_words": 2},
            [],
            {"accepted": ["urban trees"], "max_words": 2},
        ),
        (QT.SENTENCE_COMPLETION, {"accepted": ["x"]}, [], {"accepted": ["x"], "max_words": None}),
        (QT.MATCHING, {"pairs": {"1": "C", "2": "A"}}, ABCD, {"pairs": {"1": "C", "2": "A"}}),
        (
            QT.NUMERIC,
            {"value": 12.5, "tolerance": "0.05"},
            [],
            {"value": "12.5", "tolerance": "0.05"},
        ),
        (QT.NUMERIC, {"value": "3"}, [], {"value": "3", "tolerance": "0"}),
    ],
)
def test_valid_answer_keys_are_normalised(
    question_type: QuestionType, spec: dict[str, Any], keys: list[str], expected: dict[str, Any]
) -> None:
    assert validate_answer_spec(question_type, spec, keys) == expected


@pytest.mark.parametrize(
    ("question_type", "spec", "keys"),
    [
        (QT.MULTIPLE_CHOICE, {"correct": ["A", "B"]}, ABCD),  # two answers for single choice
        (QT.MULTIPLE_CHOICE, {"correct": ["E"]}, ABCD),  # not an option
        (QT.MULTIPLE_CHOICE, {"correct": ["A"]}, ["A"]),  # one option is no choice
        (QT.MULTIPLE_CHOICE, {"correct": "A"}, ABCD),  # not a list
        (QT.MULTIPLE_SELECT, {"correct": ["A", "A"]}, ABCD),  # duplicates
        (QT.MULTIPLE_SELECT, {"correct": []}, ABCD),
        (QT.TRUE_FALSE_NOT_GIVEN, {"correct": "yes"}, []),  # wrong vocabulary
        (QT.YES_NO_NOT_GIVEN, {"correct": "true"}, []),
        (QT.SHORT_ANSWER, {"accepted": []}, []),
        (QT.SHORT_ANSWER, {"accepted": ["  "]}, []),
        (QT.SHORT_ANSWER, {"accepted": ["three word answer"], "max_words": 2}, []),
        (QT.SHORT_ANSWER, {"accepted": ["x"], "max_words": True}, []),  # bool is not a limit
        (QT.SHORT_ANSWER, {"accepted": ["x"], "max_words": 0}, []),
        (QT.MATCHING, {"pairs": {}}, ABCD),
        (QT.MATCHING, {"pairs": {"1": "Z"}}, ABCD),
        (QT.NUMERIC, {}, []),
        (QT.NUMERIC, {"value": "abc"}, []),
        (QT.NUMERIC, {"value": "NaN"}, []),
        (QT.NUMERIC, {"value": "1", "tolerance": "-1"}, []),
    ],
)
def test_invalid_answer_keys_are_rejected(
    question_type: QuestionType, spec: dict[str, Any], keys: list[str]
) -> None:
    with pytest.raises(InvalidInputError, match="Invalid answer key"):
        validate_answer_spec(question_type, spec, keys)


def test_text_answers_ignore_case_spacing_and_punctuation() -> None:
    assert normalize_text_answer("  Urban   TREES. ") == "urban trees"
    assert normalize_text_answer("\uff46\uff55\uff4c\uff4c-width") == "full width"  # NFKC folding


@pytest.mark.parametrize(
    ("question_type", "spec", "response", "fraction"),
    [
        (QT.MULTIPLE_CHOICE, {"correct": ["B"]}, ["B"], "1"),
        (QT.MULTIPLE_CHOICE, {"correct": ["B"]}, ["A"], "0"),
        (QT.MULTIPLE_CHOICE, {"correct": ["B"]}, "B", "0"),  # malformed: not a list
        (QT.MULTIPLE_SELECT, {"correct": ["A", "C"]}, ["C", "A"], "1"),
        (QT.MULTIPLE_SELECT, {"correct": ["A", "C"]}, ["A"], "0"),  # all or nothing
        (QT.MULTIPLE_SELECT, {"correct": ["A", "C"]}, ["A", "B", "C"], "0"),
        (QT.TRUE_FALSE_NOT_GIVEN, {"correct": "false"}, "false", "1"),
        (QT.TRUE_FALSE_NOT_GIVEN, {"correct": "false"}, "False", "0"),
        (QT.SHORT_ANSWER, {"accepted": ["urban trees"], "max_words": 2}, "Urban trees!", "1"),
        (QT.SHORT_ANSWER, {"accepted": ["trees"], "max_words": 1}, "the trees", "0"),
        (QT.SHORT_ANSWER, {"accepted": ["trees"], "max_words": None}, "", "0"),
        (QT.SHORT_ANSWER, {"accepted": ["trees"], "max_words": None}, None, "0"),
        (QT.MATCHING, {"pairs": {"1": "C", "2": "A"}}, {"1": "C", "2": "B"}, "0.5"),
        (QT.MATCHING, {"pairs": {"1": "C", "2": "A"}}, {"1": "C", "2": "A"}, "1"),
        (QT.MATCHING, {"pairs": {"1": "C"}}, ["C"], "0"),
        (QT.NUMERIC, {"value": "12.5", "tolerance": "0.05"}, "12.54", "1"),
        (QT.NUMERIC, {"value": "12.5", "tolerance": "0.05"}, 12.6, "0"),
        (QT.NUMERIC, {"value": "12.5", "tolerance": "0"}, "twelve", "0"),
        (QT.NUMERIC, {"value": "12.5", "tolerance": "0"}, "Infinity", "0"),
        (QT.NUMERIC, {"value": "12.5", "tolerance": "0"}, "1e999999999", "0"),  # overflow
        (QT.NUMERIC, {"value": "1", "tolerance": "0"}, True, "0"),  # bool is not a number
    ],
)
def test_responses_are_scored_and_malformed_ones_score_zero(
    question_type: QuestionType, spec: dict[str, Any], response: object, fraction: str
) -> None:
    score = score_response(question_type, spec, response)
    assert score.fraction == Decimal(fraction)
    assert score.correct is (fraction == "1")
