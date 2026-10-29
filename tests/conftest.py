"""Shared fixtures and the explicit opt-in for real API tests."""

from __future__ import annotations

from dataclasses import replace

import pytest

from app.cases import load_test_cases
from app.client import OllamaClient
from app.config import load_config


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--run-api",
        action="store_true",
        default=False,
        help="运行需要本地 Ollama 服务的真实 API 测试",
    )
    parser.addoption("--model", help="覆盖 config.json 中的模型名称")
    parser.addoption("--api-timeout", type=float, help="覆盖真实 API 请求超时秒数")
    parser.addoption(
        "--case-id",
        action="append",
        default=[],
        help="只运行指定提示词，可重复使用此参数",
    )


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    selected_cases = set(config.getoption("--case-id"))
    available_cases = {
        item.callspec.params["api_case"].case_id
        for item in items
        if "api" in item.keywords and "api_case" in item.callspec.params
    }
    unknown_cases = selected_cases - available_cases
    if unknown_cases:
        raise pytest.UsageError(f"未知提示词 id：{', '.join(sorted(unknown_cases))}")

    if selected_cases:
        deselected = [
            item
            for item in items
            if "api" in item.keywords
            and item.callspec.params["api_case"].case_id not in selected_cases
        ]
        if deselected:
            config.hook.pytest_deselected(items=deselected)
            items[:] = [item for item in items if item not in deselected]

    if not config.getoption("--run-api"):
        skip_api = pytest.mark.skip(reason="未指定 --run-api，跳过真实 Ollama API 测试")
        for item in items:
            if "api" in item.keywords:
                item.add_marker(skip_api)


@pytest.fixture(scope="session")
def settings(request: pytest.FixtureRequest):
    settings = load_config()
    overrides = {}
    if request.config.getoption("--model"):
        overrides["model"] = request.config.getoption("--model")
    if request.config.getoption("--api-timeout") is not None:
        overrides["timeout_seconds"] = request.config.getoption("--api-timeout")
    return replace(settings, **overrides)


@pytest.fixture(
    params=load_test_cases(load_config().test_cases_path),
    ids=lambda case: case.case_id,
)
def api_case(request: pytest.FixtureRequest):
    return request.param


@pytest.fixture(scope="module")
def api_response_cache() -> dict:
    return {}


@pytest.fixture
def api_response(api_case, settings, api_response_cache):
    """Share one model request among the three tests for each prompt."""

    if api_case.case_id not in api_response_cache:
        response_format = (
            "json"
            if any(rule["type"] == "json_object" for rule in api_case.rules)
            else None
        )
        with OllamaClient(settings) as client:
            api_response_cache[api_case.case_id] = client.send_prompt(
                api_case.prompt, response_format=response_format
            )
    return api_response_cache[api_case.case_id]
