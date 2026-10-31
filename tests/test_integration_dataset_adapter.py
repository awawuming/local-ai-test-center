"""Exception-dataset conversion catalog tests."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from integrations.dataset_adapter import (
    DatasetAdapterError,
    build_catalog,
    extract_prompt,
    load_dataset,
    main,
    render_report,
    write_catalog,
)

pytestmark = pytest.mark.unit

VALID_BODY = {
    "model": "atlas-mini",
    "messages": [{"role": "user", "content": "写一句关于山的诗"}],
}


def make_case(
    case_id: str = "EXC-HTTP-0001",
    *,
    domain: str = "http_error",
    category: str = "http_400_missing_field",
    status: int | None = 400,
    body: object = None,
    simulation: dict | None = None,
    description: str = "返回 400，错误结构统一",
) -> dict:
    payload: dict = {
        "request": {
            "method": "POST",
            "path": "/v1/chat/completions",
            "headers": {"Authorization": "Bearer demo-token-local"},
            "body": VALID_BODY if body is None else body,
        }
    }
    if simulation is not None:
        payload["simulation"] = simulation
    return {
        "id": case_id,
        "domain": domain,
        "category": category,
        "title": "示例异常案例",
        "severity": "high",
        "input": payload,
        "expected_behavior": {
            "http_status": status,
            "description": description,
            "client_handling": "客户端按状态码降级并记录日志",
        },
        "purpose": "验证客户端处理异常的行为",
        "applicable_scenario": "回归测试",
    }


def write_dataset(path: Path, cases: list[dict], version: str = "1.0") -> Path:
    path.write_text(
        json.dumps({"schema_version": version, "cases": cases}, ensure_ascii=False),
        encoding="utf-8",
    )
    return path


def test_extract_prompt_variants():
    assert extract_prompt(make_case()) == "写一句关于山的诗"
    assert extract_prompt(make_case(body='{"messages": [oops')) is None
    assert extract_prompt(make_case(body={"model": "atlas-mini"})) is None
    assert extract_prompt(make_case(body={"messages": []})) is None
    assert extract_prompt(make_case(body={"messages": [{"content": "  "}]})) is None
    assert extract_prompt(make_case(body={"messages": [{"content": 42}]})) is None


def test_load_dataset_rejects_wrong_schema_version(tmp_path):
    path = write_dataset(tmp_path / "cases.json", [make_case()], version="2.0")
    with pytest.raises(DatasetAdapterError, match="schema_version"):
        load_dataset(path)


def test_load_dataset_rejects_duplicate_ids(tmp_path):
    path = write_dataset(
        tmp_path / "cases.json",
        [make_case(), make_case(category="http_401_missing_auth")],
    )
    with pytest.raises(DatasetAdapterError, match="id 重复"):
        load_dataset(path)


def test_load_dataset_rejects_missing_required_field(tmp_path):
    case = make_case()
    del case["expected_behavior"]
    path = write_dataset(tmp_path / "cases.json", [case])
    with pytest.raises(DatasetAdapterError, match="缺少字段"):
        load_dataset(path)


def test_build_catalog_classifies_every_case():
    cases = [
        make_case(
            "EXC-HTTP-0001",
            category="http_429_rate_limited",
            status=429,
            description="返回 429，并携带 Retry-After: 30 响应头。",
        ),
        make_case(
            "EXC-HTTP-0002",
            category="http_400_malformed_json",
            body='{"model": "atlas-mini",',
        ),
        make_case(
            "EXC-NET-0001",
            domain="network_anomaly",
            category="net_degraded_slow_response",
            status=None,
            simulation={"type": "slow_response", "params": {"delay_ms": 30000}},
        ),
        make_case(
            "EXC-NET-0002",
            domain="network_anomaly",
            category="net_connection_refused",
            status=None,
            simulation={"type": "connection_refused", "params": {"port": 8001}},
        ),
        make_case(
            "EXC-BIZ-0001",
            domain="model_business_error",
            category="biz_empty_completion",
            status=200,
            simulation={"type": "empty_completion", "params": {"choices_count": 1}},
        ),
    ]

    catalog = build_catalog(cases, source_path="cases.json")
    counts = catalog["counts"]

    assert counts["total"] == 5
    assert counts["prompt_available"] == 4
    assert counts["prompt_missing"] == 1
    assert counts["core_draft"] == 4
    assert counts["core_blocked"] == 1
    assert counts["mock_draft"] == 3
    assert counts["mock_manual"] == 1
    assert counts["mock_unsupported"] == 1

    by_id = {record["case_id"]: record for record in catalog["cases"]}
    rate_limited = by_id["EXC-HTTP-0001"]["mock"]["draft"]
    assert rate_limited["response"]["status"] == 429
    assert rate_limited["response"]["headers"]["Retry-After"] == "30"
    assert rate_limited["match"] == {"method": "POST", "path": "/v1/chat/completions"}

    slow = by_id["EXC-NET-0001"]["mock"]["draft"]
    assert slow["behavior"] == {"delay_ms": 30000}

    assert by_id["EXC-NET-0002"]["mock"]["status"] == "unsupported"
    assert by_id["EXC-BIZ-0001"]["mock"]["status"] == "manual"
    assert all("Authorization" not in json.dumps(record) for record in catalog["cases"])


def test_duplicate_request_bodies_are_reported():
    cases = [
        make_case("EXC-HTTP-0001"),
        make_case("EXC-HTTP-0002"),
        make_case(
            "EXC-NET-0001", domain="network_anomaly", status=None, body={"other": 1}
        ),
    ]
    catalog = build_catalog(cases, source_path="cases.json")

    assert catalog["counts"]["duplicate_request_groups"] == 1
    assert catalog["counts"]["duplicate_request_cases"] == 2


def test_catalog_is_deterministic():
    cases = [
        make_case(),
        make_case("EXC-BIZ-0001", domain="model_business_error", status=200),
    ]
    first = build_catalog(cases, source_path="cases.json")
    second = build_catalog(cases, source_path="cases.json")
    assert first == second


def test_http_case_without_status_is_unsupported():
    catalog = build_catalog([make_case(status=None)], source_path="cases.json")
    assert catalog["cases"][0]["mock"]["status"] == "unsupported"


def test_render_report_states_non_convertible_limits():
    catalog = build_catalog([make_case()], source_path="cases.json")
    report = render_report(catalog)
    assert "异常数据集转换报告" in report
    assert "核心用例草稿" in report
    assert "1 条案例" in report
    assert "不能直接转换" in report


def test_cli_writes_catalog_and_optional_report(tmp_path):
    dataset = write_dataset(tmp_path / "cases.json", [make_case()])
    output = tmp_path / "out" / "catalog.json"
    report = tmp_path / "out" / "report.md"

    assert main([str(dataset), "--output", str(output), "--report", str(report)]) == 0

    catalog = json.loads(output.read_text(encoding="utf-8"))
    assert catalog["counts"]["total"] == 1
    assert "异常数据集转换报告" in report.read_text(encoding="utf-8")
    assert not list(output.parent.glob("*.tmp"))


def test_cli_reports_invalid_dataset(tmp_path):
    path = write_dataset(tmp_path / "cases.json", [make_case()], version="9.9")
    output = tmp_path / "catalog.json"
    assert main([str(path), "--output", str(output)]) == 2
    assert not output.exists()


def test_generated_mock_drafts_validate_against_mock_schema(monkeypatch):
    source = os.environ.get("MOCK_API_SERVER_SRC")
    if not source or not Path(source).is_dir():
        pytest.skip("MOCK_API_SERVER_SRC 未设置；跳过 Mock 契约验证")
    monkeypatch.syspath_prepend(str(Path(source) / "src"))
    monkeypatch.syspath_prepend(source)

    from mock_api_server.config import MockConfig

    cases = [
        make_case(
            "EXC-HTTP-0001",
            category="http_429_rate_limited",
            status=429,
            description="返回 429，并携带 Retry-After: 30 响应头。",
        ),
        make_case(
            "EXC-NET-0001",
            domain="network_anomaly",
            category="net_read_timeout",
            status=None,
            simulation={"type": "read_timeout", "params": {"stall_ms": 60000}},
        ),
        make_case(
            "EXC-NET-0002",
            domain="network_anomaly",
            category="net_degraded_slow_response",
            status=None,
            simulation={"type": "slow_response", "params": {"ttfb_ms": 8000}},
        ),
    ]
    catalog = build_catalog(cases, source_path="cases.json")
    drafts = [
        record["mock"]["draft"]
        for record in catalog["cases"]
        if record["mock"]["status"] == "draft"
    ]
    assert len(drafts) == 3
    config = MockConfig.model_validate({"scenarios": drafts})
    assert [scenario.response.status for scenario in config.scenarios] == [
        429,
        200,
        200,
    ]


def test_real_dataset_counts():
    source = os.environ.get("EXCEPTION_DATASET_SRC")
    if not source or not Path(source).is_dir():
        pytest.skip("EXCEPTION_DATASET_SRC 未设置；跳过真实数据集验证")

    schema_version, cases = load_dataset(Path(source) / "data" / "cases.json")
    catalog = build_catalog(
        cases,
        source_path=str(Path(source) / "data" / "cases.json"),
        dataset_schema_version=schema_version,
    )
    counts = catalog["counts"]

    assert counts["total"] == 204
    assert counts["by_domain"] == {
        "http_error": 92,
        "model_business_error": 64,
        "network_anomaly": 48,
    }
    assert len(counts["by_category"]) == 28
    assert counts["prompt_available"] == 185
    assert counts["prompt_missing"] == 19
    assert counts["core_draft"] == 185
    assert counts["core_blocked"] == 19
    assert counts["mock_draft"] == 102
    assert counts["mock_manual"] == 64
    assert counts["mock_unsupported"] == 38
    assert counts["duplicate_request_cases"] == 153
    assert counts["duplicate_request_groups"] == 3
