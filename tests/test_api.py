"""Opt-in integration tests against the configured local Ollama model."""

import pytest

from app.client import check_response, extract_answer
from app.validation import validate_answer

pytestmark = pytest.mark.api


def test_status_code(api_case, api_response):
    """真实 API 应返回 HTTP 200。"""
    assert api_response.status_code == 200, (
        f"用例 {api_case.case_id} 返回 HTTP {api_response.status_code}，"
        f"响应摘要：{api_response.text[:200]!r}"
    )


def test_response_contract(api_case, api_response):
    """真实响应应是有效 JSON，并包含非空 message.content。"""
    result = check_response(api_response)
    answer = extract_answer(result)
    assert answer, f"用例 {api_case.case_id} 的回答为空白"


@pytest.mark.quality
def test_answer_quality(api_case, api_response):
    """模型回答应满足该提示词配置的全部确定性规则。"""
    answer = extract_answer(check_response(api_response))
    failures = validate_answer(answer, api_case.rules)
    assert not failures, (
        f"用例 {api_case.case_id} 的回答检查失败：{failures}；"
        f"实际回答：{answer!r}"
    )
