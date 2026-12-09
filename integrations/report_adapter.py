"""Adapt core structured pytest results to test-report-generator schema 1.0.

The core result shape is pytest-centric (``nodeid``/``outcome``/seconds). The
report generator expects business-centric fields (``case_id``/``status``/
milliseconds) and rejects unknown keys. This module performs that translation
without importing the peripheral project, so it stays dependency-free.

Usage::

    python -m integrations.report_adapter reports/web-results.json \
        --target "ollama:deepseek-r1:8b@http://127.0.0.1:11434" \
        --output-dir reports/report-input
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from app.config import PROJECT_ROOT, load_config
from app.results import results_validation_error

SCHEMA_VERSION = "1.0"
_COLLECTION_CASE_ID = "COLLECTION-ERROR"
_NO_TESTS_CASE_ID = "NO-TESTS"
_UNSAFE_FILENAME = re.compile(r"[^A-Za-z0-9_.-]+")


class ReportAdapterError(ValueError):
    """The core result cannot be translated into a trustworthy report input."""


@dataclass(frozen=True)
class AdaptedRun:
    """One translated run plus non-fatal notes for the operator."""

    payload: dict[str, Any]
    warnings: tuple[str, ...] = ()


def _derive_started_at(finished_at: str, duration: float) -> tuple[str, str | None]:
    """Best-effort ``finished_at - duration``; core does not record a start time."""

    try:
        finished = datetime.fromisoformat(finished_at)
    except ValueError:
        return finished_at, (
            f"无法解析 finished_at={finished_at!r}，started_at 直接复用 finished_at"
        )
    if not isinstance(duration, (int, float)):
        return finished_at, "summary.duration 不是数字，started_at 直接复用 finished_at"
    return (finished - timedelta(seconds=float(duration))).isoformat(), None


def _case_category(nodeid: str) -> str:
    """Use the test file as the report category; core has no business category."""

    prefix = nodeid.split("::", 1)[0].strip()
    return prefix or "unknown"


def _synthetic_case(
    payload: dict[str, Any], case_ids: set[str]
) -> tuple[dict[str, Any], str]:
    """Keep collection errors visible without discarding completed tests."""

    collection_errors = payload["summary"]["collection_errors"]
    if collection_errors:
        case_id = _COLLECTION_CASE_ID
        suffix = 1
        while case_id in case_ids:
            case_id = f"{_COLLECTION_CASE_ID}-{suffix}"
            suffix += 1
        return (
            {
                "case_id": case_id,
                "title": "测试收集阶段失败",
                "category": "collection",
                "status": "error",
                "duration_ms": 0.0,
                "error_code": "COLLECTION_ERROR",
                "error_message": f"收集阶段失败 {collection_errors} 项；核心结果未保留详情",
            },
            "已生成一条收集错误汇总，非实际执行的测试用例",
        )
    return (
        {
            "case_id": _NO_TESTS_CASE_ID,
            "title": "本次运行未收集到测试用例",
            "category": "collection",
            "status": "error",
            "duration_ms": 0.0,
            "error_code": "NO_TESTS",
            "error_message": f"pytest 退出码 {payload['exit_status']}，没有逐项结果",
        },
        "本次运行没有逐项结果，已生成一条“无测试用例”用例",
    )


def _adapt_test(test: dict[str, Any]) -> dict[str, Any]:
    duration = test["duration"]
    message = test.get("message")
    return {
        "case_id": test["nodeid"],
        "title": test["name"],
        "category": _case_category(test["nodeid"]),
        "status": test["outcome"],
        "duration_ms": round(float(duration) * 1000, 3),
        "error_code": None,
        "error_message": message if isinstance(message, str) and message else None,
    }


def adapt_results(
    payload: object,
    *,
    target: str,
    started_at: str | None = None,
) -> AdaptedRun:
    """Translate one core result payload into a report-generator RunResult dict."""

    if isinstance(payload, dict) and payload.get("run_id") == "":
        raise ReportAdapterError("run_id 为空；请通过 Web 控制台运行或注入 LATC_RUN_ID")

    reason = results_validation_error(payload)
    if reason is not None:
        raise ReportAdapterError(f"核心结果无效：{reason}")
    assert isinstance(payload, dict)  # narrowed by results_validation_error

    run_id = payload["run_id"]
    if not isinstance(run_id, str) or not run_id:
        raise ReportAdapterError("run_id 为空；请通过 Web 控制台运行或注入 LATC_RUN_ID")
    if not isinstance(target, str) or not target.strip():
        raise ReportAdapterError("target 不能为空；请传入模型/服务标识")

    warnings: list[str] = []
    summary = payload["summary"]
    tests = payload["tests"]

    results = [_adapt_test(test) for test in tests]
    if summary["collection_errors"] or not results:
        case_ids = {result["case_id"] for result in results}
        synthetic, note = _synthetic_case(payload, case_ids)
        results.append(synthetic)
        warnings.append(note)

    if started_at is None:
        started_at, note = _derive_started_at(
            payload["finished_at"], summary["duration"]
        )
        if note:
            warnings.append(note)

    adapted = {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "started_at": started_at,
        "finished_at": payload["finished_at"],
        "target": target.strip(),
        "results": results,
    }
    return AdaptedRun(payload=adapted, warnings=tuple(warnings))


def default_target(config_path: str | Path | None = None) -> str:
    """Build a stable target label from the core configuration."""

    settings = load_config(config_path) if config_path else load_config()
    return f"ollama:{settings.model}@{settings.base_url}"


def _safe_run_name(run_id: str) -> str:
    cleaned = _UNSAFE_FILENAME.sub("_", run_id).strip("._")[:48].rstrip("._")
    digest = hashlib.sha256(run_id.encode("utf-8")).hexdigest()
    # Always prefix and hash: case folding and lossy cleanup can both alias IDs.
    return f"run-{cleaned or 'id'}-{digest}"


def write_adapted_run(adapted: AdaptedRun, output_dir: Path) -> Path:
    """Write a portable, stable file; re-exporting one ID replaces that ID only."""

    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"{_safe_run_name(adapted.payload['run_id'])}.json"
    data = json.dumps(adapted.payload, ensure_ascii=False, indent=2) + "\n"
    # Unique temp names also isolate concurrent writers targeting the same ID.
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=output_dir,
            prefix=".report-",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            handle.write(data)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="integrations.report_adapter",
        description="把核心结构化测试结果转换为 test-report-generator 的输入 JSON",
    )
    parser.add_argument(
        "inputs", nargs="+", type=Path, help="核心结果 JSON（可为多次运行）"
    )
    parser.add_argument("--target", help="报告中的被测目标；默认读取 config.json")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=PROJECT_ROOT / "reports" / "report-input",
        help="输出目录（默认 reports/report-input）",
    )
    args = parser.parse_args(argv)

    try:
        target = args.target or default_target()
        written: list[Path] = []
        for input_path in args.inputs:
            try:
                raw = json.loads(input_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ReportAdapterError(f"无法读取 {input_path}：{exc}") from exc
            adapted = adapt_results(raw, target=target)
            written.append(write_adapted_run(adapted, args.output_dir))
            for warning in adapted.warnings:
                print(f"[提示] {warning}")
        for path in written:
            print(path)
    except ReportAdapterError as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
