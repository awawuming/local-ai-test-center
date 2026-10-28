"""Deterministic answer-quality rule tests."""

import pytest

from app.validation import validate_answer, validate_rule

pytestmark = [pytest.mark.unit, pytest.mark.quality]


@pytest.mark.parametrize(
    ("answer", "rule"),
    [
        ("答案是 2", {"type": "contains_any", "values": ["2", "二"]}),
        ("中国北京", {"type": "contains_all", "values": ["中国", "北京"]}),
        ("答案：苹果", {"type": "regex", "pattern": r"^答案：.+$"}),
        (
            '{"status":"ok","extra":1}',
            {"type": "json_object", "expected": {"status": "ok"}},
        ),
    ],
)
def test_valid_answers_pass(answer, rule):
    assert validate_answer(answer, [rule]) == []


@pytest.mark.parametrize(
    ("answer", "rule", "message"),
    [
        ("3", {"type": "contains_any", "values": ["2", "二"]}, "任一预期关键词"),
        ("北京", {"type": "contains_all", "values": ["中国", "北京"]}, "缺少必要关键词"),
        ("苹果", {"type": "regex", "pattern": r"^答案：.+$"}, "不符合正则格式"),
        ("```json\n{}\n```", {"type": "json_object", "expected": {}}, "不是有效 JSON"),
        ("[]", {"type": "json_object", "expected": {}}, "顶层不是对象"),
        ('{"status":"bad"}', {"type": "json_object", "expected": {"status": "ok"}}, "字段 'status'"),
    ],
)
def test_invalid_answers_return_explanations(answer, rule, message):
    failures = validate_answer(answer, [rule])
    assert len(failures) == 1
    assert message in failures[0]


def test_blank_answer_is_reported():
    assert validate_answer("  ", []) == ["模型回答为空白"]


@pytest.mark.parametrize(
    "rule",
    [
        {"type": "unknown"},
        {"type": "contains_any", "values": []},
        {"type": "contains_all", "values": [""]},
        {"type": "regex", "pattern": "["},
        {"type": "json_object", "expected": []},
    ],
)
def test_invalid_rule_is_rejected(rule):
    with pytest.raises(ValueError):
        validate_rule(rule)
