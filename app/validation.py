"""Explainable, deterministic checks for model answers."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

SUPPORTED_RULES = {"contains_any", "contains_all", "regex", "json_object"}


def validate_rule(rule: Mapping[str, Any]) -> None:
    """Validate one rule without inspecting a model answer."""

    if not isinstance(rule, Mapping):
        raise ValueError("每条规则必须是 JSON 对象")
    rule_type = rule.get("type")
    if rule_type not in SUPPORTED_RULES:
        raise ValueError(f"不支持的规则类型：{rule_type!r}")

    if rule_type in {"contains_any", "contains_all"}:
        values = rule.get("values")
        if (
            not isinstance(values, list)
            or not values
            or any(not isinstance(value, str) or not value for value in values)
        ):
            raise ValueError(f"{rule_type} 规则的 values 必须是非空字符串数组")
    elif rule_type == "regex":
        pattern = rule.get("pattern")
        if not isinstance(pattern, str) or not pattern:
            raise ValueError("regex 规则的 pattern 必须是非空字符串")
        try:
            re.compile(pattern)
        except re.error as exc:
            raise ValueError(f"regex 规则无效：{exc}") from exc
    elif not isinstance(rule.get("expected"), dict):
        raise ValueError("json_object 规则的 expected 必须是 JSON 对象")


def _same_json_value(actual: object, expected: object) -> bool:
    """Compare decoded JSON values, without treating booleans as numbers."""

    pairs = [(actual, expected)]
    while pairs:
        left, right = pairs.pop()
        if isinstance(right, dict):
            if not isinstance(left, dict) or left.keys() != right.keys():
                return False
            pairs.extend((left[key], value) for key, value in right.items())
        elif isinstance(right, list):
            if not isinstance(left, list) or len(left) != len(right):
                return False
            pairs.extend(zip(left, right))
        elif isinstance(left, bool) != isinstance(right, bool) or left != right:
            return False
    return True


def _check_rule(answer: str, rule: Mapping[str, Any]) -> str | None:
    rule_type = rule["type"]
    if rule_type == "contains_any":
        values = rule["values"]
        if not any(value in answer for value in values):
            return f"回答未包含任一预期关键词：{values}"
    elif rule_type == "contains_all":
        missing = [value for value in rule["values"] if value not in answer]
        if missing:
            return f"回答缺少必要关键词：{missing}"
    elif rule_type == "regex":
        if re.search(rule["pattern"], answer) is None:
            return f"回答不符合正则格式：{rule['pattern']}"
    elif rule_type == "json_object":
        try:
            actual = json.loads(answer)
        except json.JSONDecodeError:
            return "回答不是有效 JSON"
        if not isinstance(actual, dict):
            return "回答的 JSON 顶层不是对象"
        for key, expected_value in rule["expected"].items():
            if key not in actual:
                return f"JSON 缺少字段 {key!r}"
            if not _same_json_value(actual[key], expected_value):
                return f"JSON 字段 {key!r} 应为 {expected_value!r}，实际为 {actual[key]!r}"
    return None


def validate_answer(
    answer: str, rules: Sequence[Mapping[str, Any]]
) -> list[str]:
    """Return all failed rule descriptions; an empty list means success."""

    failures: list[str] = []
    if not answer.strip():
        failures.append("模型回答为空白")
    for rule in rules:
        validate_rule(rule)
        failure = _check_rule(answer, rule)
        if failure:
            failures.append(failure)
    return failures
