"""Mock-profile config and Ollama-shaped scenario contract tests."""

from __future__ import annotations

import json
import os
import random
from pathlib import Path

import pytest
import requests

from app.cases import load_test_cases
from app.config import PROJECT_ROOT, load_config

pytestmark = pytest.mark.unit

SCENARIO_PATH = PROJECT_ROOT / "integrations" / "mock" / "scenarios.ollama.json"
MOCK_CONFIG_PATH = PROJECT_ROOT / "integrations" / "config.mock.json"


def build_chat_body(model: str, prompt: str, response_format: str | None = None) -> str:
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
    }
    if response_format is not None:
        payload["format"] = response_format
    prepared = requests.Request(
        "POST", "http://127.0.0.1:8000/api/chat", json=payload
    ).prepare()
    return prepared.body.decode("utf-8")


def test_mock_profile_loads_expected_settings():
    settings = load_config(MOCK_CONFIG_PATH)

    assert settings.base_url == "http://127.0.0.1:8000"
    assert settings.model == "deepseek-r1:8b"
    assert (
        settings.test_cases_path
        == (PROJECT_ROOT / "data" / "test_cases.json").resolve()
    )
    assert len(load_test_cases(settings.test_cases_path)) == 3


def test_env_var_selects_mock_profile(monkeypatch):
    monkeypatch.setenv("LATC_CONFIG", str(MOCK_CONFIG_PATH))
    assert load_config().base_url == "http://127.0.0.1:8000"


def test_scenario_file_matches_core_prompt_shapes(monkeypatch):
    source = os.environ.get("MOCK_API_SERVER_SRC")
    if not source or not Path(source).is_dir():
        pytest.skip("MOCK_API_SERVER_SRC 未设置；跳过外部 Mock 契约验证")
    package_root = Path(source) / "src"
    monkeypatch.syspath_prepend(str(package_root if package_root.is_dir() else source))

    from mock_api_server.config import load_config as load_mock_config
    from mock_api_server.engine import order_scenarios, select_scenario

    config = load_mock_config(SCENARIO_PATH)
    ordered = order_scenarios(config.scenarios)
    cases = {
        case.case_id: case
        for case in load_test_cases((PROJECT_ROOT / "data" / "test_cases.json"))
    }

    def pick(prompt: str, response_format: str | None = None):
        body = build_chat_body("deepseek-r1:8b", prompt, response_format)
        return select_scenario(
            ordered, "POST", "/api/chat", body, random.Random(0), assume_sorted=True
        )

    addition = pick(cases["addition"].prompt)
    assert addition is not None and addition.id == "ollama-chat-addition"
    assert addition.response.body["message"]["content"] == "2"

    capital = pick(cases["capital"].prompt)
    assert capital is not None and capital.id == "ollama-chat-capital"
    assert capital.response.body["message"]["content"] == "北京"

    json_case = pick(cases["json_format"].prompt, "json")
    assert json_case is not None and json_case.id == "ollama-chat-json-format"
    assert json.loads(json_case.response.body["message"]["content"]) == {"status": "ok"}

    default = pick("你好")
    assert default is not None and default.id == "ollama-chat-default"

    timeout = pick("trigger-timeout")
    assert timeout is not None and timeout.id == "ollama-chat-timeout"
    assert timeout.behavior.hold_indefinitely is True

    server_error = pick("trigger-500")
    assert server_error is not None and server_error.response.status == 500

    rate_limited = pick("trigger-429")
    assert rate_limited is not None and rate_limited.response.status == 429
    assert rate_limited.response.headers["Retry-After"] == "30"

    slow = pick("trigger-slow")
    assert slow is not None and slow.behavior.delay_ms == 3000

    tags = select_scenario(
        ordered, "GET", "/api/tags", "", random.Random(0), assume_sorted=True
    )
    assert tags is not None and tags.id == "ollama-tags"
    names = [item["name"] for item in tags.response.body["models"]]
    assert "deepseek-r1:8b" in names
