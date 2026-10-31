"""Command-line environment checks kept separate from the test suite."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .cases import load_test_cases
from .client import OllamaClient
from .config import load_config
from .errors import ConfigError, OllamaError


def main() -> int:
    parser = argparse.ArgumentParser(description="检查 Local AI Test Center 运行环境")
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="配置文件路径；缺省时使用 LATC_CONFIG，再回退到 config.json",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    print(f"Python：{sys.version.split()[0]}")
    try:
        settings = load_config(args.config)
        cases = load_test_cases(settings.test_cases_path)
        print(f"配置：通过（模型 {settings.model}，{len(cases)} 组提示词）")
        with OllamaClient(settings) as client:
            models = client.list_models()
        if settings.model not in models:
            available = "、".join(models) if models else "无"
            print(f"模型：未安装 {settings.model}；可用模型：{available}")
            print(f"请先运行：ollama pull {settings.model}")
            return 1
        print(f"Ollama：连接成功，模型 {settings.model} 已安装")
    except (ConfigError, OllamaError) as exc:
        print(f"环境检查失败：{exc}")
        return 1

    print("环境检查通过，可以运行 python -m pytest --run-api")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
