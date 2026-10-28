"""Stable fault simulation without disabling the real Ollama service."""

from unittest.mock import Mock

import pytest
import requests

from app.client import OllamaClient
from app.errors import (
    OllamaConnectionError,
    OllamaRequestError,
    OllamaTimeoutError,
)

pytestmark = [pytest.mark.unit, pytest.mark.errors]


@pytest.mark.parametrize(
    ("transport_error", "expected_error", "message"),
    [
        (
            requests.exceptions.Timeout("模拟超时"),
            OllamaTimeoutError,
            "调用本地模型超时",
        ),
        (
            requests.exceptions.ConnectionError("模拟断连"),
            OllamaConnectionError,
            "无法连接本地 Ollama 服务",
        ),
        (
            requests.exceptions.RequestException("模拟传输错误"),
            OllamaRequestError,
            "Ollama 请求失败",
        ),
    ],
)
def test_transport_errors_are_converted(
    settings, transport_error, expected_error, message
):
    """连接、超时和其他传输错误应转换为可区分的项目异常。"""
    session = Mock(spec=requests.Session)
    session.request.side_effect = transport_error
    client = OllamaClient(settings, session=session)

    with pytest.raises(expected_error, match=message) as caught:
        client.send_prompt("测试提示词")
    assert caught.value.__cause__ is transport_error
