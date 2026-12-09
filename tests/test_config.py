"""Configuration and reusable prompt-case validation tests."""

import json
from pathlib import Path

import pytest

from app.cases import load_test_cases
from app.config import CONFIG_ENV_VAR, default_config_path, load_config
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


def test_env_var_selects_mock_config(monkeypatch, tmp_path):
    config_path = write_json(
        tmp_path / "mock.json", VALID_CONFIG | {"model": "mock-model"}
    )
    monkeypatch.setenv(CONFIG_ENV_VAR, str(config_path))

    assert default_config_path() == config_path
    assert load_config().model == "mock-model"


def test_explicit_config_path_beats_env_var(monkeypatch, tmp_path):
    real = write_json(tmp_path / "real.json", VALID_CONFIG | {"model": "real-model"})
    monkeypatch.setenv(CONFIG_ENV_VAR, str(tmp_path / "missing.json"))

    assert load_config(real).model == "real-model"


def test_missing_env_config_is_explained(monkeypatch, tmp_path):
    monkeypatch.setenv(CONFIG_ENV_VAR, str(tmp_path / "missing.json"))
    with pytest.raises(ConfigError, match="无法读取配置文件"):
        load_config()


def test_default_prompt_cases_are_reusable():
    settings = load_config()
    cases = load_test_cases(settings.test_cases_path)
    assert [case.case_id for case in cases] == ["addition", "capital", "json_format"]
    assert all(case.prompt and case.rules for case in cases)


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


@pytest.mark.parametrize(
    ("filename", "loader", "description"),
    [
        ("settings.json", load_config, "配置文件"),
        ("prompts.json", load_test_cases, "测试用例文件"),
    ],
)
def test_invalid_utf8_reports_document_path(tmp_path, filename, loader, description):
    path = tmp_path / filename
    path.write_bytes(b"{\xff}")
    with pytest.raises(ConfigError) as error:
        loader(path)
    assert description in str(error.value)
    assert str(path) in str(error.value)
    assert "UTF-8" in str(error.value)


@pytest.mark.parametrize("invalid_type", [[], {}, 42, None, "unknown"])
def test_bad_rule_type_reports_case_and_rule_number(tmp_path, invalid_type):
    path = write_json(
        tmp_path / "cases.json",
        {"cases": [{"id": "identify_me", "prompt": "p", "rules": [
            {"type": "contains_all", "values": ["a"]},
            {"type": invalid_type},
        ]}]},
    )
    with pytest.raises(ConfigError) as error:
        load_test_cases(path)
    message = str(error.value)
    assert str(path) in message
    assert "identify_me" in message
    assert "第 2 条" in message
    assert "不支持的规则类型" in message
