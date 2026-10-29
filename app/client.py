"""Ollama HTTP client, response parsing, and request logging."""

from __future__ import annotations

import logging
import time
from typing import Any

import requests

from .config import Settings
from .errors import (
    OllamaConnectionError,
    OllamaHTTPError,
    OllamaRequestError,
    OllamaResponseError,
    OllamaTimeoutError,
)

logger = logging.getLogger(__name__)


def check_response(response: requests.Response) -> dict[str, Any]:
    """Require HTTP 200 and a JSON object, with specific failure messages."""

    if response.status_code != 200:
        raise OllamaHTTPError(f"API 请求失败，HTTP 状态码：{response.status_code}")
    try:
        result = response.json()
    except ValueError as exc:
        raise OllamaResponseError("API 返回的不是有效 JSON") from exc
    if not isinstance(result, dict):
        raise OllamaResponseError("API 返回的 JSON 顶层必须是对象")
    return result


def extract_answer(result: object) -> str:
    """Extract a non-blank answer after validating each response field."""

    if not isinstance(result, dict):
        raise OllamaResponseError("响应数据必须是字典")
    if "message" not in result:
        raise OllamaResponseError("响应中缺少 message 字段")
    message = result["message"]
    if not isinstance(message, dict):
        raise OllamaResponseError("响应中的 message 字段必须是对象")
    if "content" not in message:
        raise OllamaResponseError("响应中缺少 content 字段")
    content = message["content"]
    if not isinstance(content, str):
        raise OllamaResponseError("响应中的 content 字段必须是字符串")
    answer = content.strip()
    if not answer:
        raise OllamaResponseError("模型回答为空白")
    return answer


class OllamaClient:
    """Small synchronous client for local Ollama API endpoints."""

    def __init__(
        self, settings: Settings, session: requests.Session | None = None
    ) -> None:
        self.settings = settings
        self.session = session or requests.Session()
        # Local requests must not be redirected through a system proxy.
        self.session.trust_env = False

    def _request(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        try:
            return self.session.request(
                method=method,
                url=url,
                timeout=self.settings.timeout_seconds,
                **kwargs,
            )
        except requests.exceptions.Timeout as exc:
            logger.error("Ollama 请求超时：model=%s", self.settings.model)
            raise OllamaTimeoutError(
                f"调用本地模型超时（{self.settings.timeout_seconds:g} 秒）"
            ) from exc
        except requests.exceptions.ConnectionError as exc:
            logger.error("无法连接 Ollama：url=%s", url)
            raise OllamaConnectionError(
                f"无法连接本地 Ollama 服务：{self.settings.base_url}"
            ) from exc
        except requests.exceptions.RequestException as exc:
            logger.error("Ollama 请求失败：%s", exc)
            raise OllamaRequestError(f"Ollama 请求失败：{exc}") from exc

    def send_prompt(
        self, prompt: str, *, response_format: str | None = None
    ) -> requests.Response:
        """Send one non-streaming chat request and return its raw response."""

        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("提示词必须是非空字符串")
        payload = {
            "model": self.settings.model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
        }
        if response_format is not None:
            payload["format"] = response_format
        logger.info("开始调用本地模型：model=%s", self.settings.model)
        started = time.perf_counter()
        response = self._request("POST", self.settings.chat_url, json=payload)
        elapsed = time.perf_counter() - started
        logger.info(
            "模型请求结束：model=%s，HTTP %s，耗时 %.2f 秒",
            self.settings.model,
            response.status_code,
            elapsed,
        )
        return response

    def request_chat(self, prompt: str) -> dict[str, Any]:
        """Send a prompt and return its validated JSON response."""

        return check_response(self.send_prompt(prompt))

    def chat(self, prompt: str) -> str:
        """Send a prompt and return the validated model answer."""

        return extract_answer(self.request_chat(prompt))

    def list_models(self) -> list[str]:
        """Return installed model names reported by the Ollama tags API."""

        result = check_response(self._request("GET", self.settings.tags_url))
        models = result.get("models")
        if not isinstance(models, list):
            raise OllamaResponseError("模型列表响应中缺少 models 数组")
        names: list[str] = []
        for item in models:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                raise OllamaResponseError("模型列表中存在无效模型记录")
            names.append(item["name"])
        return names

    def close(self) -> None:
        self.session.close()

    def __enter__(self) -> OllamaClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
