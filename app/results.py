"""Shared schema for structured pytest results.

The collector and the web console both use this module. Keeping the shape and
the validator in one place prevents the producer and consumer from drifting.
"""

from __future__ import annotations

import math
from collections import Counter
from datetime import datetime, timezone

RESULT_OUTCOMES = frozenset({"passed", "failed", "error", "skipped"})
SUMMARY_COUNTS = ("total", "passed", "failed", "errors", "skipped")
TEST_COUNT_FIELDS = ("passed", "failed", "errors", "skipped")


def is_non_negative_int(value: object) -> bool:
    """Accept real integers only; bool is not a count."""

    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def is_non_negative_finite_number(value: object) -> bool:
    """Reject bools, NaN, Infinity, oversized ints, and negative durations."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value) and value >= 0
    except OverflowError:
        # int is too large to compare as a float, so it is not a duration.
        return False


def build_results_payload(
    *,
    run_id: str,
    exit_status: int,
    tests: list[dict],
    collection_errors: list[str] | tuple[str, ...] = (),
    finished_at: str | None = None,
) -> dict:
    """Build the payload written by the collector and rendered by the web UI."""

    counts = Counter(test["outcome"] for test in tests)
    return {
        "run_id": run_id,
        "finished_at": finished_at or datetime.now(timezone.utc).isoformat(),
        "exit_status": int(exit_status),
        "summary": {
            "total": len(tests),
            "passed": counts.get("passed", 0),
            "failed": counts.get("failed", 0),
            "errors": counts.get("error", 0),
            "skipped": counts.get("skipped", 0),
            "collection_errors": len(collection_errors),
            "duration": round(sum(test["duration"] for test in tests), 3),
        },
        "tests": tests,
    }


def results_validation_error(payload: object) -> str | None:
    """Return the first reason the structured result cannot be trusted."""

    if not isinstance(payload, dict):
        return "顶层不是 JSON 对象"
    run_id = payload.get("run_id")
    if not isinstance(run_id, str) or not run_id:
        return "run_id 缺失或不是非空字符串"
    finished_at = payload.get("finished_at")
    if not isinstance(finished_at, str) or not finished_at:
        return "finished_at 缺失或不是非空字符串"
    if not is_non_negative_int(payload.get("exit_status")):
        return "exit_status 必须是非负整数"
    summary = payload.get("summary")
    if not isinstance(summary, dict):
        return "summary 必须是 JSON 对象"
    tests = payload.get("tests")
    if not isinstance(tests, list):
        return "tests 必须是列表"

    for field in SUMMARY_COUNTS:
        if not is_non_negative_int(summary.get(field)):
            return f"summary.{field} 必须是非负整数"
    if not is_non_negative_int(summary.get("collection_errors")):
        return "summary.collection_errors 必须是非负整数"
    if not is_non_negative_finite_number(summary.get("duration")):
        return "summary.duration 必须是有限非负数字"
    if summary["total"] != sum(summary[field] for field in TEST_COUNT_FIELDS):
        return "summary.total 与通过、失败、错误、跳过计数之和不一致"
    if len(tests) != summary["total"]:
        return "tests 数量与 summary.total 不一致"

    counts = {field: 0 for field in TEST_COUNT_FIELDS}
    for index, test in enumerate(tests):
        if not isinstance(test, dict):
            return f"tests[{index}] 不是 JSON 对象"
        nodeid = test.get("nodeid")
        if not isinstance(nodeid, str) or not nodeid:
            return f"tests[{index}].nodeid 缺失或不是非空字符串"
        name = test.get("name")
        if not isinstance(name, str) or not name:
            return f"tests[{index}].name 缺失或不是非空字符串"
        outcome = test.get("outcome")
        if not isinstance(outcome, str) or outcome not in RESULT_OUTCOMES:
            return f"tests[{index}].outcome 不在允许枚举中"
        if not is_non_negative_finite_number(test.get("duration")):
            return f"tests[{index}].duration 必须是有限非负数字"
        if not isinstance(test.get("message"), str):
            return f"tests[{index}].message 必须是字符串"
        counts["errors" if outcome == "error" else outcome] += 1

    for field in TEST_COUNT_FIELDS:
        if counts[field] != summary[field]:
            return f"summary.{field} 与 tests 逐项统计不一致"
    return None


def results_are_renderable(payload: object) -> bool:
    """Reject result shapes the web UI cannot render or trust."""

    return results_validation_error(payload) is None
