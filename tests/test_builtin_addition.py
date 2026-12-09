"""Regression for the shipped addition case, through the usual answer evaluator."""
import json
from pathlib import Path

import pytest

from app.validation import validate_answer

_CASES = Path(__file__).resolve().parents[1] / "data" / "test_cases.json"
_ADDITION = next(
    case for case in json.loads(_CASES.read_text(encoding="utf-8"))["cases"]
    if case["id"] == "addition"
)


@pytest.mark.unit
@pytest.mark.parametrize("answer", ["2", " 2\n", "二", "２"])
def test_correct_standalone_answer_passes(answer):
    assert validate_answer(answer, _ADDITION["rules"]) == []


@pytest.mark.unit
@pytest.mark.parametrize("answer", ["12", "20", "-2", "2.5", "二十", "12 或 2", "答案是 2", "1+1=2", "2\n12"])
def test_other_numbers_or_extra_text_fail(answer):
    assert validate_answer(answer, _ADDITION["rules"])
