"""Load and validate project settings from JSON."""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from .errors import ConfigError

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config.json"
CONFIG_ENV_VAR = "LATC_CONFIG"


@dataclass(frozen=True)
class Settings:
    """Runtime settings for the local Ollama client."""

    base_url: str
    model: str
    timeout_seconds: float
    test_cases_path: Path

    @property
    def chat_url(self) -> str:
        return f"{self.base_url}/api/chat"

    @property
    def tags_url(self) -> str:
        return f"{self.base_url}/api/tags"


def _read_json(path: Path, description: str) -> object:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ConfigError(f"{description}不是有效 UTF-8：{path}") from exc
    except OSError as exc:
        raise ConfigError(f"无法读取{description}：{path}；{exc}") from exc

    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ConfigError(
            f"{description}不是有效 JSON：{path}；第 {exc.lineno} 行第 {exc.colno} 列"
        ) from exc


def default_config_path() -> Path:
    """Allow an alternate config (for example a Mock profile) without editing files."""

    override = os.environ.get(CONFIG_ENV_VAR)
    return Path(override) if override else DEFAULT_CONFIG_PATH


def load_config(path: str | Path | None = None) -> Settings:
    """Read settings and reject missing or invalid values early.

    ``path`` wins when given; otherwise ``LATC_CONFIG`` is used, falling back to
    the repository's ``config.json``.
    """

    config_path = (
        Path(path).resolve() if path is not None else default_config_path().resolve()
    )
    data = _read_json(config_path, "配置文件")
    if not isinstance(data, dict):
        raise ConfigError("配置文件顶层必须是 JSON 对象")

    base_url = data.get("base_url")
    if not isinstance(base_url, str) or not base_url.strip():
        raise ConfigError("配置项 base_url 必须是非空字符串")
    base_url = base_url.strip().rstrip("/")
    parsed_url = urlsplit(base_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
        raise ConfigError("配置项 base_url 必须是有效的 http 或 https 地址")

    model = data.get("model")
    if not isinstance(model, str) or not model.strip():
        raise ConfigError("配置项 model 必须是非空字符串")

    timeout = data.get("timeout_seconds")
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not math.isfinite(timeout)
        or timeout <= 0
    ):
        raise ConfigError("配置项 timeout_seconds 必须是大于 0 的有限数字")

    cases_file = data.get("test_cases_file", "data/test_cases.json")
    if not isinstance(cases_file, str) or not cases_file.strip():
        raise ConfigError("配置项 test_cases_file 必须是非空字符串")
    cases_path = Path(cases_file)
    if not cases_path.is_absolute():
        cases_path = config_path.parent / cases_path

    return Settings(
        base_url=base_url,
        model=model.strip(),
        timeout_seconds=float(timeout),
        test_cases_path=cases_path.resolve(),
    )


def read_json_data(path: str | Path, description: str) -> object:
    """Read a UTF-8 JSON document for other project modules."""

    return _read_json(Path(path), description)
