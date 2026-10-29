"""Environment-check command tests without contacting Ollama."""

from typing import ClassVar

import pytest

import app.doctor as doctor
from app.config import Settings
from app.errors import ConfigError, OllamaError

pytestmark = pytest.mark.unit


def make_settings(tmp_path):
    return Settings(
        base_url="http://127.0.0.1:11434",
        model="test-model",
        timeout_seconds=10,
        test_cases_path=tmp_path / "cases.json",
    )


class FakeClient:
    models: ClassVar[list[str]] = ["test-model"]
    error: ClassVar[Exception | None] = None

    def __init__(self, settings):
        self.settings = settings

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def list_models(self):
        if self.error is not None:
            raise self.error
        return list(self.models)


@pytest.fixture
def doctor_environment(monkeypatch, tmp_path):
    settings = make_settings(tmp_path)
    monkeypatch.setattr(doctor, "load_config", lambda path: settings)
    monkeypatch.setattr(doctor, "load_test_cases", lambda path: [object(), object()])
    monkeypatch.setattr(doctor, "OllamaClient", FakeClient)
    monkeypatch.setattr(doctor.sys, "argv", ["doctor"])
    FakeClient.models = ["test-model"]
    FakeClient.error = None
    return settings


def test_doctor_passes_when_model_is_available(doctor_environment, capsys):
    assert doctor.main() == 0
    output = capsys.readouterr().out
    assert "配置：通过（模型 test-model，2 组提示词）" in output
    assert "Ollama：连接成功" in output
    assert "环境检查通过" in output


def test_doctor_reports_missing_model(doctor_environment, capsys):
    FakeClient.models = ["another-model"]

    assert doctor.main() == 1
    output = capsys.readouterr().out
    assert "模型：未安装 test-model" in output
    assert "ollama pull test-model" in output


def test_doctor_reports_configuration_error(doctor_environment, monkeypatch, capsys):
    def fail_to_load(path):
        raise ConfigError("bad config")

    monkeypatch.setattr(doctor, "load_config", fail_to_load)

    assert doctor.main() == 1
    assert "环境检查失败：bad config" in capsys.readouterr().out


def test_doctor_reports_ollama_error(doctor_environment, capsys):
    FakeClient.error = OllamaError("service unavailable")

    assert doctor.main() == 1
    assert "环境检查失败：service unavailable" in capsys.readouterr().out
