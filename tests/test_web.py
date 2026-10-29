"""Web console command construction and asset tests."""

import pytest

from app.config import PROJECT_ROOT
from app.web import build_pytest_command

pytestmark = pytest.mark.unit


def option_value(command, option):
    return command[command.index(option) + 1]


def test_offline_command_does_not_enable_real_api():
    command = build_pytest_command({"suite": "offline"})
    assert command[1:3] == ["-m", "pytest"]
    assert "--run-api" not in command
    assert "--html=reports/web-report.html" in command
    assert "--results-json=reports/web-results.json" in command
    assert "--results-md=reports/web-results.md" in command


def test_real_api_command_applies_all_web_selections():
    command = build_pytest_command(
        {
            "suite": "api",
            "model": "deepseek-r1:8b",
            "timeout_seconds": 90,
            "case_ids": ["addition", "json_format"],
        }
    )
    assert "--run-api" in command
    assert option_value(command, "--model") == "deepseek-r1:8b"
    assert option_value(command, "--api-timeout") == "90"
    assert command[-2:] == ["-m", "api"]
    selected = [command[index + 1] for index, value in enumerate(command) if value == "--case-id"]
    assert selected == ["addition", "json_format"]


@pytest.mark.parametrize("suite", ["errors", "response"])
def test_marker_suite_uses_matching_marker(suite):
    command = build_pytest_command({"suite": suite})
    assert command[-2:] == ["-m", suite]
    assert "--run-api" not in command


@pytest.mark.parametrize(
    "options",
    [
        {"suite": "unknown"},
        {"suite": "api", "model": "", "timeout_seconds": 90, "case_ids": ["addition"]},
        {"suite": "api", "model": "m", "timeout_seconds": 0, "case_ids": ["addition"]},
        {"suite": "api", "model": "m", "timeout_seconds": True, "case_ids": ["addition"]},
        {"suite": "api", "model": "m", "timeout_seconds": 90, "case_ids": []},
        {"suite": "api", "model": "m", "timeout_seconds": 90, "case_ids": ["unknown"]},
        {"suite": "api", "model": "m", "timeout_seconds": 90, "case_ids": ["addition", "addition"]},
    ],
)
def test_invalid_web_selection_is_rejected(options):
    with pytest.raises(ValueError):
        build_pytest_command(options)


def test_web_assets_and_launcher_exist():
    for relative_path in [
        "web/index.html",
        "web/styles.css",
        "web/app.js",
        "web/favicon.svg",
        "启动测试中心.bat",
    ]:
        assert (PROJECT_ROOT / relative_path).is_file(), relative_path
