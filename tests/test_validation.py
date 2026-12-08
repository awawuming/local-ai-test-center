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


@pytest.mark.parametrize(
    ("answer", "expected", "passes"),
    [
        ("{}", {"due": None}, False),
        ('{"due":null,"extra":3}', {"due": None}, True),
        ('{"count":true}', {"count": 1}, False),
        ('{"enabled":0}', {"enabled": False}, False),
        ('{"values":[false]}', {"values": [0]}, False),
        ('{"meta":{"items":[1]}}', {"meta": {"items": [True]}}, False),
        ('{"meta":{"items":[true,1.0]},"extra":0}', {"meta": {"items": [True, 1]}}, True),
        ('{"value":1.0}', {"value": 1}, True),
        ('{"list":[2,1]}', {"list": [1, 2]}, False),
        ('{"meta":{"required":1,"extra":2}}', {"meta": {"required": 1}}, False),
    ],
    ids=[
        "missing-is-not-null", "explicit-null-with-extra", "bool-is-not-a-count",
        "number-is-not-a-bool", "nested-list-bool", "nested-object-array-bool",
        "nested-json-match", "same-number", "array-order", "nested-object-exact",
    ],
)
def test_json_object_compares_json_values(answer, expected, passes):
    errors = validate_answer(answer, [{"type": "json_object", "expected": expected}])
    assert (errors == []) is passes
    if not passes:
        assert len(errors) == 1
        assert repr(next(iter(expected))) in errors[0]
