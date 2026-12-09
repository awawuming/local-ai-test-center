"""Load reusable prompt cases used by parameterized API tests."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import read_json_data
from .errors import ConfigError
from .validation import validate_rule


@dataclass(frozen=True)
class PromptCase:
    """One prompt and the deterministic rules applied to its answer."""

    case_id: str
    prompt: str
    rules: tuple[dict[str, Any], ...]


def load_test_cases(path: str | Path) -> list[PromptCase]:
    """Load prompt cases and report data errors before calling a model."""

    case_path = Path(path)
    data = read_json_data(case_path, "测试用例文件")
    if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
        raise ConfigError("测试用例文件必须包含 cases 数组")
    if not data["cases"]:
        raise ConfigError("测试用例文件中的 cases 数组不能为空")

    cases: list[PromptCase] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(data["cases"], start=1):
        location = f"第 {index} 个测试用例"
        if not isinstance(item, dict):
            raise ConfigError(f"{location}必须是 JSON 对象")
        case_id = item.get("id")
        prompt = item.get("prompt")
        rules = item.get("rules")
        if not isinstance(case_id, str) or not case_id.strip():
            raise ConfigError(f"{location}的 id 必须是非空字符串")
        if case_id in seen_ids:
            raise ConfigError(f"测试用例 id 重复：{case_id}")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ConfigError(f"测试用例 {case_id} 的 prompt 必须是非空字符串")
        if not isinstance(rules, list) or not rules:
            raise ConfigError(f"测试用例 {case_id} 的 rules 必须是非空数组")
        for rule_index, rule in enumerate(rules, start=1):
            try:
                validate_rule(rule)
            except ValueError as exc:
                raise ConfigError(
                    f"测试用例 {case_id} 的规则无效（第 {rule_index} 条；{case_path}）：{exc}"
                ) from exc

        seen_ids.add(case_id)
        cases.append(PromptCase(case_id, prompt.strip(), tuple(rules)))
    return cases
