"""Convert the exception dataset into an auditable integration catalog.

The dataset describes expected behavior, not executable assertions. Most cases
share identical request bodies and none carry machine-checkable expectations,
so this module deliberately does **not** emit core ``data/test_cases.json``
entries. It produces:

* prompt drafts for cases that contain ``messages[0].content``;
* ready-to-paste Mock scenarios for HTTP statuses and two network anomalies;
* explicit "manual" / "unsupported" reasons for everything else.

Usage::

    python -m integrations.dataset_adapter \
        "D:/练手练习/ai-外包/ai-api-exception-dataset/data/cases.json" \
        --output reports/dataset-catalog.json \
        --report reports/dataset-conversion.md
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from app.config import PROJECT_ROOT

SCHEMA_VERSION = "1.0"
SUPPORTED_DATASET_SCHEMA = "1.0"
DOMAINS = ("http_error", "network_anomaly", "model_business_error")
SEVERITIES = ("critical", "high", "medium", "low")
_REQUIRED_CASE_KEYS = (
    "id",
    "domain",
    "category",
    "title",
    "severity",
    "input",
    "expected_behavior",
    "purpose",
    "applicable_scenario",
)
_RETRY_AFTER = re.compile(r"Retry-After:\s*(\d+)", re.IGNORECASE)
_UNSUPPORTED_NETWORK_REASONS = {
    "connection_refused": "需要目标端口无监听；Mock 进程本身在监听，无法模拟",
    "connection_timeout": "TCP 连接可以建立；Mock 无法模拟连接阶段超时",
    "dns_failure": "需要 DNS 解析失败；Mock 使用 IP 直连，不经过 DNS",
    "ssl_error": "Mock 不提供 TLS 握手失败",
    "connection_reset": "Mock 无法在传输中发送 TCP RST",
    "truncated_response": "Mock 总是发送完整响应，无法截断响应体",
}
_UNSUPPORTED_SLOW_REASONS = {
    "jitter": "需要延迟/正常两个场景按概率配合，单个场景无法表达抖动",
    "low_throughput": "Mock 不做字节级限速，无法模拟低吞吐",
}


def _limitations(total: int) -> list[str]:
    return [
        f"数据集只描述预期行为，不包含可执行的断言规则；{total} 条案例均不能直接转换为核心 data/test_cases.json。",
        "可提取提示词的案例只生成草稿；需人工补充核心规则后才能写入 data/test_cases.json。",
        "同一 method/path 下大量案例的请求体完全相同，Mock 无法仅凭 method/path/body 区分；HTTP 与网络场景必须在独立 Mock 进程中逐条回放。",
        "Mock 不支持连接拒绝、连接阶段超时、DNS 失败、TLS 握手失败、TCP reset、响应截断。",
        "业务异常需要人工编写完整响应体；数据集只提供 simulation 参数。",
    ]


class DatasetAdapterError(ValueError):
    """The dataset cannot be read or does not match the documented shape."""


def _require_mapping(value: object, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise DatasetAdapterError(f"{label} 必须是 JSON 对象")
    return value


def _validate_case(case: object, index: int) -> dict[str, Any]:
    label = f"cases[{index}]"
    record = _require_mapping(case, label)
    missing = [key for key in _REQUIRED_CASE_KEYS if key not in record]
    if missing:
        raise DatasetAdapterError(f"{label} 缺少字段：{', '.join(missing)}")

    case_id = record["id"]
    if not isinstance(case_id, str) or not case_id:
        raise DatasetAdapterError(f"{label}.id 必须是非空字符串")
    label = f"{label} ({case_id})"

    if record["domain"] not in DOMAINS:
        raise DatasetAdapterError(f"{label}.domain 必须是 {', '.join(DOMAINS)} 之一")
    if record["severity"] not in SEVERITIES:
        raise DatasetAdapterError(f"{label}.severity 取值无效：{record['severity']!r}")
    if not isinstance(record["category"], str) or not record["category"]:
        raise DatasetAdapterError(f"{label}.category 必须是非空字符串")

    payload = _require_mapping(record["input"], f"{label}.input")
    request = _require_mapping(payload.get("request"), f"{label}.input.request")
    if request.get("method") not in ("GET", "POST"):
        raise DatasetAdapterError(f"{label}.input.request.method 必须是 GET 或 POST")
    path = request.get("path")
    if not isinstance(path, str) or not path.startswith("/"):
        raise DatasetAdapterError(f"{label}.input.request.path 必须以 / 开头")

    simulation = payload.get("simulation")
    if simulation is not None:
        simulation = _require_mapping(simulation, f"{label}.input.simulation")
        if not isinstance(simulation.get("type"), str) or not simulation["type"]:
            raise DatasetAdapterError(f"{label}.input.simulation.type 必须是非空字符串")
        _require_mapping(simulation.get("params"), f"{label}.input.simulation.params")

    expected = _require_mapping(
        record["expected_behavior"], f"{label}.expected_behavior"
    )
    status = expected.get("http_status")
    if status is not None and (
        not isinstance(status, int)
        or isinstance(status, bool)
        or not 100 <= status <= 599
    ):
        raise DatasetAdapterError(
            f"{label}.expected_behavior.http_status 必须是 100-599 的整数或 null"
        )
    for key in ("description", "client_handling"):
        if not isinstance(expected.get(key), str) or not expected[key].strip():
            raise DatasetAdapterError(
                f"{label}.expected_behavior.{key} 必须是非空字符串"
            )
    return record


def load_dataset(path: str | Path) -> tuple[str, list[dict[str, Any]]]:
    """Read and structurally validate one dataset document."""

    dataset_path = Path(path)
    try:
        document = json.loads(dataset_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DatasetAdapterError(f"无法读取数据集 {dataset_path}：{exc}") from exc

    root = _require_mapping(document, "数据集顶层")
    version = root.get("schema_version")
    if version != SUPPORTED_DATASET_SCHEMA:
        raise DatasetAdapterError(
            f"不支持的 schema_version：{version!r}；期望 {SUPPORTED_DATASET_SCHEMA!r}"
        )
    cases = root.get("cases")
    if not isinstance(cases, list) or not cases:
        raise DatasetAdapterError("cases 必须是非空数组")

    validated: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, case in enumerate(cases):
        record = _validate_case(case, index)
        case_id = record["id"]
        if case_id in seen:
            raise DatasetAdapterError(f"案例 id 重复：{case_id}")
        seen.add(case_id)
        validated.append(record)
    return version, validated


def extract_prompt(case: dict[str, Any]) -> str | None:
    """Return ``messages[0].content`` when it is a non-empty string."""

    body = case["input"]["request"].get("body")
    if not isinstance(body, dict):
        return None
    messages = body.get("messages")
    if not isinstance(messages, list) or not messages:
        return None
    first = messages[0]
    if not isinstance(first, dict):
        return None
    content = first.get("content")
    if isinstance(content, str) and content.strip():
        return content
    return None


def _body_fingerprint(case: dict[str, Any]) -> tuple[str, str, str]:
    request = case["input"]["request"]
    body = request.get("body")
    if isinstance(body, str):
        canonical = body
    else:
        canonical = json.dumps(
            body, ensure_ascii=True, sort_keys=True, separators=(",", ":")
        )
    return (request["method"], request["path"], canonical)


def _mock_draft_id(case_id: str) -> str:
    return f"dataset-{case_id}"


def _mock_for_http(case: dict[str, Any]) -> dict[str, Any]:
    request = case["input"]["request"]
    expected = case["expected_behavior"]
    status = expected["http_status"]
    if not isinstance(status, int) or isinstance(status, bool):
        return {
            "status": "unsupported",
            "draft": None,
            "reason": f"http_error 缺少有效状态码：{status!r}",
        }
    headers: dict[str, str] = {}
    retry_after = _RETRY_AFTER.search(expected["description"])
    if retry_after:
        headers["Retry-After"] = retry_after.group(1)
    response: dict[str, Any] = {
        "status": status,
        "body": {
            "error": {
                "code": case["category"],
                "message": f"（mock）{case['title']}",
            }
        },
    }
    if headers:
        response["headers"] = headers
    return {
        "status": "draft",
        "isolation": "one_case_per_mock_process",
        "draft": {
            "id": _mock_draft_id(case["id"]),
            "match": {"method": request["method"], "path": request["path"]},
            "response": response,
        },
        "reason": "HTTP 状态码可直接映射；同路径存在大量相同请求体，必须逐条启动独立 Mock 进程",
    }


def _mock_for_network(case: dict[str, Any]) -> dict[str, Any]:
    request = case["input"]["request"]
    simulation = case["input"].get("simulation") or {}
    simulation_type = simulation.get("type")
    params = simulation.get("params") or {}
    draft = {
        "id": _mock_draft_id(case["id"]),
        "match": {"method": request["method"], "path": request["path"]},
        "response": {
            "status": 200,
            "body": {"message": "（mock）网络异常模拟；正常客户端不应收到此响应"},
        },
    }

    if simulation_type == "slow_response":
        if "delay_ms" in params:
            delay = params.get("delay_ms")
            reason = "slow_response.delay_ms 直接映射为 Mock behavior.delay_ms"
        else:
            delay = params.get("ttfb_ms")
            reason = "slow_response.ttfb_ms 映射为响应前延迟（Mock 的 delay 在响应头之前生效）"
        if isinstance(delay, int) and not isinstance(delay, bool) and delay >= 0:
            draft["behavior"] = {"delay_ms": delay}
            return {
                "status": "draft",
                "isolation": "one_case_per_mock_process",
                "draft": draft,
                "reason": reason,
            }
        mode = str(params.get("mode"))
        return {
            "status": "unsupported",
            "draft": None,
            "reason": _UNSUPPORTED_SLOW_REASONS.get(
                mode, f"slow_response 参数无法映射为 Mock 行为：{params}"
            ),
        }
    elif simulation_type == "read_timeout":
        draft["behavior"] = {"hold_indefinitely": True}
        return {
            "status": "draft",
            "isolation": "one_case_per_mock_process",
            "draft": draft,
            "reason": "read_timeout 用 hold_indefinitely 模拟；客户端必须依靠自身超时结束",
        }

    reason = _UNSUPPORTED_NETWORK_REASONS.get(
        str(simulation_type), f"Mock 无法模拟 network_anomaly/{simulation_type}"
    )
    return {"status": "unsupported", "draft": None, "reason": reason}


def _mock_for_business() -> dict[str, Any]:
    return {
        "status": "manual",
        "draft": None,
        "reason": "数据集仅提供 simulation 参数，未提供完整响应体；需人工编写 Mock 响应",
    }


def _mock_capability(case: dict[str, Any]) -> dict[str, Any]:
    domain = case["domain"]
    if domain == "http_error":
        return _mock_for_http(case)
    if domain == "network_anomaly":
        return _mock_for_network(case)
    return _mock_for_business()


def _core_capability(prompt: str | None) -> dict[str, Any]:
    if prompt is None:
        return {
            "status": "blocked",
            "reason": "请求体没有 messages[0].content 文本，无法生成提示词用例",
        }
    return {
        "status": "draft",
        "reason": "提示词可提取；数据集不含机器可校验的期望答案，需人工编写 rules 后才能写入 data/test_cases.json",
    }


def build_catalog(
    cases: list[dict[str, Any]],
    *,
    source_path: str,
    dataset_schema_version: str = SUPPORTED_DATASET_SCHEMA,
) -> dict[str, Any]:
    """Build one deterministic catalog payload."""

    fingerprint_groups: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    for case in cases:
        fingerprint_groups[_body_fingerprint(case)].append(case["id"])

    records: list[dict[str, Any]] = []
    for case in cases:
        prompt = extract_prompt(case)
        simulation = case["input"].get("simulation")
        records.append(
            {
                "case_id": case["id"],
                "domain": case["domain"],
                "category": case["category"],
                "title": case["title"],
                "severity": case["severity"],
                "request": {
                    "method": case["input"]["request"]["method"],
                    "path": case["input"]["request"]["path"],
                },
                "expected": {
                    "http_status": case["expected_behavior"]["http_status"],
                    "description": case["expected_behavior"]["description"],
                    "client_handling": case["expected_behavior"]["client_handling"],
                },
                "simulation": (
                    {
                        "type": simulation["type"],
                        "params": simulation["params"],
                    }
                    if simulation is not None
                    else None
                ),
                "prompt": prompt,
                "core": _core_capability(prompt),
                "mock": _mock_capability(case),
            }
        )

    domain_counts = Counter(record["domain"] for record in records)
    category_counts = Counter(record["category"] for record in records)
    mock_counts = Counter(record["mock"]["status"] for record in records)
    core_counts = Counter(record["core"]["status"] for record in records)
    duplicate_groups = [
        case_ids for case_ids in fingerprint_groups.values() if len(case_ids) > 1
    ]
    duplicate_cases = sum(len(case_ids) for case_ids in duplicate_groups)

    counts = {
        "total": len(records),
        "by_domain": dict(sorted(domain_counts.items())),
        "by_category": dict(sorted(category_counts.items())),
        "prompt_available": sum(
            1 for record in records if record["prompt"] is not None
        ),
        "prompt_missing": sum(1 for record in records if record["prompt"] is None),
        "core_draft": core_counts.get("draft", 0),
        "core_blocked": core_counts.get("blocked", 0),
        "mock_draft": mock_counts.get("draft", 0),
        "mock_manual": mock_counts.get("manual", 0),
        "mock_unsupported": mock_counts.get("unsupported", 0),
        "distinct_request_groups": len(fingerprint_groups),
        "duplicate_request_groups": len(duplicate_groups),
        "duplicate_request_cases": duplicate_cases,
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "source": {
            "path": source_path,
            "schema_version": dataset_schema_version,
            "case_count": len(records),
        },
        "counts": counts,
        "limitations": _limitations(len(records)),
        "cases": records,
    }


def render_report(catalog: dict[str, Any]) -> str:
    """Render a short human-readable conversion report."""

    counts = catalog["counts"]
    lines = [
        "# 异常数据集转换报告",
        "",
        f"- 来源：`{catalog['source']['path']}`",
        f"- 数据集 schema：{catalog['source']['schema_version']}",
        f"- 案例总数：{counts['total']}",
        "",
        "## 总览",
        "",
        "| 维度 | 数量 |",
        "| --- | ---: |",
    ]
    for domain, total in counts["by_domain"].items():
        lines.append(f"| {domain} | {total} |")
    lines.extend(
        [
            f"| 可提取提示词 | {counts['prompt_available']} |",
            f"| 核心用例草稿 | {counts['core_draft']} |",
            f"| 核心用例阻塞 | {counts['core_blocked']} |",
            f"| Mock 场景草稿 | {counts['mock_draft']} |",
            f"| Mock 需人工编写 | {counts['mock_manual']} |",
            f"| Mock 不支持 | {counts['mock_unsupported']} |",
            f"| 重复请求体案例 | {counts['duplicate_request_cases']} |",
            "",
            "## 限制",
            "",
        ]
    )
    lines.extend(f"- {item}" for item in catalog["limitations"])
    lines.append("")
    return "\n".join(lines)


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(path)


def write_catalog(catalog: dict[str, Any], output_path: str | Path) -> Path:
    path = Path(output_path)
    _write_text(path, json.dumps(catalog, ensure_ascii=False, indent=2) + "\n")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="integrations.dataset_adapter",
        description="把 ai-api-exception-dataset 转换为可审计的集成目录（不生成可执行核心用例）",
    )
    parser.add_argument("dataset", type=Path, help="数据集 cases.json 路径")
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "reports" / "dataset-catalog.json",
        help="目录 JSON 输出路径（默认 reports/dataset-catalog.json）",
    )
    parser.add_argument(
        "--report",
        type=Path,
        help="可选：同时输出 Markdown 转换报告",
    )
    args = parser.parse_args(argv)

    try:
        schema_version, cases = load_dataset(args.dataset)
        catalog = build_catalog(
            cases,
            source_path=str(args.dataset),
            dataset_schema_version=schema_version,
        )
        written = write_catalog(catalog, args.output)
        if args.report:
            _write_text(args.report, render_report(catalog))
            print(args.report)
    except DatasetAdapterError as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 2

    counts = catalog["counts"]
    print(
        f"案例 {counts['total']}；提示词可提取 {counts['prompt_available']}；"
        f"Mock 草稿 {counts['mock_draft']}；Mock 不支持 {counts['mock_unsupported']}；"
        f"核心可直接执行 0"
    )
    print(written)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
