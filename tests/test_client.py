"""Client behavior tests with an isolated requests session."""

from unittest.mock import Mock

import pytest
import requests

from app.client import OllamaClient

pytestmark = pytest.mark.unit


def make_client(settings, result=None):
    session = Mock(spec=requests.Session)
    response = Mock()
    response.status_code = 200
    response.json.return_value = result or {"message": {"content": "2"}}
    session.request.return_value = response
    return OllamaClient(settings, session=session), session, response


def test_chat_uses_configured_model_url_timeout_and_prompt(settings):
    """请求应使用配置中的地址、模型和超时，并禁用流式响应。"""
    client, session, _ = make_client(settings)

    assert client.chat("1+1？") == "2"
    call = session.request.call_args
    assert call.kwargs["method"] == "POST"
    assert call.kwargs["url"] == settings.chat_url
    assert call.kwargs["timeout"] == settings.timeout_seconds
    assert call.kwargs["json"] == {
        "model": settings.model,
        "messages": [{"role": "user", "content": "1+1？"}],
        "stream": False,
    }

    client.send_prompt("只输出 JSON", response_format="json")
    call = session.request.call_args
    assert call.kwargs["json"]["format"] == "json"


def test_client_disables_environment_proxy(settings):
    client, session, _ = make_client(settings)
    assert session.trust_env is False


@pytest.mark.parametrize("prompt", ["", "   ", None])
def test_client_rejects_blank_prompt_before_request(settings, prompt):
    client, session, _ = make_client(settings)
    with pytest.raises(ValueError, match="提示词必须是非空字符串"):
        client.send_prompt(prompt)
    session.request.assert_not_called()


def test_list_models_reads_names(settings):
    client, _, _ = make_client(
        settings, result={"models": [{"name": "deepseek-r1:8b"}]}
    )
    assert client.list_models() == ["deepseek-r1:8b"]


def test_context_manager_closes_session(settings):
    client, session, _ = make_client(settings)
    with client:
        pass
    session.close.assert_called_once_with()
