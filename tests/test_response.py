"""Response schema and malformed-data tests."""

from unittest.mock import Mock

import pytest

from app.client import check_response, extract_answer
from app.errors import OllamaHTTPError, OllamaResponseError

pytestmark = [pytest.mark.unit, pytest.mark.response]


def make_response(status=200, json_data=None):
    response = Mock()
    response.status_code = status
    response.json.return_value = (
        {"message": {"content": " 2\n"}} if json_data is None else json_data
    )
    return response


def test_extract_answer_strips_whitespace():
    """正常响应应提取 content 并去除首尾空白。"""
    assert extract_answer({"message": {"content": " 2\n"}}) == "2"


@pytest.mark.parametrize(
    ("result", "message"),
    [
        ([], "响应数据必须是字典"),
        ({}, "缺少 message"),
        ({"message": []}, "message 字段必须是对象"),
        ({"message": {}}, "缺少 content"),
        ({"message": {"content": 2}}, "content 字段必须是字符串"),
        ({"message": {"content": " \n"}}, "回答为空白"),
    ],
)
def test_extract_answer_rejects_invalid_data(result, message):
    """字段缺失、类型错误或空白回答应给出明确错误。"""
    with pytest.raises(OllamaResponseError, match=message):
        extract_answer(result)


def test_check_response_accepts_json_object():
    assert check_response(make_response()) == {"message": {"content": " 2\n"}}


@pytest.mark.parametrize("status", [400, 404, 500])
def test_check_response_rejects_http_errors(status):
    """非 200 响应应报告实际状态码，且不尝试解析回答。"""
    with pytest.raises(OllamaHTTPError, match=f"状态码：{status}"):
        check_response(make_response(status=status))


def test_check_response_rejects_invalid_json():
    response = make_response()
    response.json.side_effect = ValueError("invalid JSON")
    with pytest.raises(OllamaResponseError, match="不是有效 JSON"):
        check_response(response)


def test_check_response_rejects_non_object_json():
    with pytest.raises(OllamaResponseError, match="顶层必须是对象"):
        check_response(make_response(json_data=["not", "an", "object"]))
