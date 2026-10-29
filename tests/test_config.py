"""Configuration and reusable prompt-case validation tests."""

import json
from pathlib import Path

import pytest

from app.cases import load_test_cases
from app.config import PACKAGE_ROOT, load_config
from app.errors import ConfigError

pytestmark = pytest.mark.unit

VALID_CONFIG = {
    "base_url": "http://127.0.0.1:11434/",
    "model": "deepseek-r1:8b",
    "timeout_seconds": 180,
    "test_cases_file": "data/test_cases.json",
}


def write_json(path: Path, data) -> Path:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_load_config_resolves_case_path_relative_to_config(tmp_path):
    config_path = write_json(tmp_path / "config.json", VALID_CONFIG)
    settings = load_config(config_path)

    assert settings.base_url == "http://127.0.0.1:11434"
    assert settings.chat_url == "http://127.0.0.1:11434/api/chat"
    assert settings.model == "deepseek-r1:8b"
    assert settings.timeout_seconds == 180
    assert settings.test_cases_path == (tmp_path / "data/test_cases.json").resolve()


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"base_url": ""}, "base_url"),
        ({"base_url": "ftp://localhost"}, "base_url"),
        ({"model": " "}, "model"),
        ({"timeout_seconds": 0}, "timeout_seconds"),
        ({"timeout_seconds": True}, "timeout_seconds"),
        ({"timeout_seconds": float("inf")}, "timeout_seconds"),
        ({"test_cases_file": ""}, "test_cases_file"),
    ],
)
def test_invalid_config_is_explained(tmp_path, override, message):
    data = VALID_CONFIG | override
    config_path = write_json(tmp_path / "config.json", data)
    with pytest.raises(ConfigError, match=message):
        load_config(config_path)


def test_missing_config_is_explained(tmp_path):
    with pytest.raises(ConfigError, match="无法读取配置文件"):
        load_config(tmp_path / "missing.json")


def test_invalid_config_json_reports_location(tmp_path):
    config_path = tmp_path / "config.json"
    config_path.write_text('{"model": }', encoding="utf-8")
    with pytest.raises(ConfigError, match="第 1 行"):
        load_config(config_path)


def test_default_prompt_cases_are_reusable():
    settings = load_config()
    cases = load_test_cases(settings.test_cases_path)
    assert [case.case_id for case in cases] == ["addition", "capital", "json_format"]
    assert all(case.prompt and case.rules for case in cases)


def test_packaged_default_config_resolves_prompt_cases():
    settings = load_config(PACKAGE_ROOT / "config.json")
    cases = load_test_cases(settings.test_cases_path)
    assert [case.case_id for case in cases] == ["addition", "capital", "json_format"]


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({}, "cases 数组"),
        ({"cases": []}, "不能为空"),
        ({"cases": ["bad"]}, "必须是 JSON 对象"),
        ({"cases": [{"id": "a", "prompt": "p", "rules": []}]}, "rules"),
        (
            {
                "cases": [
                    {
                        "id": "a",
                        "prompt": "p",
                        "rules": [{"type": "contains_any", "values": ["p"]}],
                    },
                    {
                        "id": "a",
                        "prompt": "p",
                        "rules": [{"type": "contains_any", "values": ["p"]}],
                    },
                ]
            },
            "id 重复",
        ),
        (
            {"cases": [{"id": "a", "prompt": "p", "rules": [{"type": "unknown"}]}]},
            "规则无效",
        ),
    ],
)
def test_invalid_prompt_cases_are_rejected(tmp_path, data, message):
    case_path = write_json(tmp_path / "cases.json", data)
    with pytest.raises(ConfigError, match=message):
        load_test_cases(case_path)
