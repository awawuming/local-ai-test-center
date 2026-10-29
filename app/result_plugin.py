"""Small pytest plugin that writes structured and Markdown test reports."""

from __future__ import annotations

import json
import os
import platform
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest


_OUTCOME_PRIORITY = {"passed": 0, "skipped": 1, "failed": 2}
_TEST_MODE_LABELS = {"offline": "离线", "real_api": "真实 API"}


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--results-json", help="将逐项测试结果写入指定 JSON 文件")
    parser.addoption("--results-md", help="将测试摘要写入指定 Markdown 文件")


def pytest_configure(config: pytest.Config) -> None:
    json_output = config.getoption("--results-json")
    markdown_output = config.getoption("--results-md")
    if json_output or markdown_output:
        test_mode = (
            "real_api"
            if config.getoption("--run-api", default=False)
            else "offline"
        )
        collector = ResultCollector(
            Path(json_output) if json_output else None,
            markdown_output=Path(markdown_output) if markdown_output else None,
            test_mode=test_mode,
        )
        config.pluginmanager.register(collector, "result-collector")


def build_report(
    tests: list[dict[str, Any]],
    *,
    exitstatus: int,
    test_mode: str,
    started_at: str,
    finished_at: str | None = None,
) -> dict[str, Any]:
    """Build one report payload shared by JSON and Markdown outputs."""

    counts = Counter(test["outcome"] for test in tests)
    return {
        "run_id": os.environ.get("LATC_RUN_ID", ""),
        "started_at": started_at,
        "finished_at": finished_at or datetime.now(timezone.utc).isoformat(),
        "exit_status": int(exitstatus),
        "python_version": platform.python_version(),
        "pytest_version": pytest.__version__,
        "test_mode": test_mode,
        "summary": {
            "total": len(tests),
            "passed": counts.get("passed", 0),
            "failed": counts.get("failed", 0),
            "skipped": counts.get("skipped", 0),
            "duration": round(sum(test["duration"] for test in tests), 3),
        },
        "tests": tests,
    }


def render_markdown(report: dict[str, Any]) -> str:
    """Render the shared report payload as a concise Markdown document."""

    summary = report["summary"]
    mode = _TEST_MODE_LABELS.get(report["test_mode"], report["test_mode"])
    lines = [
        "# 测试报告",
        "",
        f"- 开始时间：{report['started_at']}",
        f"- 完成时间：{report['finished_at']}",
        f"- Python：{report['python_version']}",
        f"- pytest：{report['pytest_version']}",
        f"- 测试模式：{mode}",
        f"- 退出码：{report['exit_status']}",
        "",
        "## 汇总",
        "",
        "| 总数 | 通过 | 失败 | 跳过 | 耗时 |",
        "| ---: | ---: | ---: | ---: | ---: |",
        (
            f"| {summary['total']} | {summary['passed']} | "
            f"{summary['failed']} | {summary['skipped']} | "
            f"{summary['duration']:.3f}s |"
        ),
        "",
        "## 失败用例",
        "",
    ]
    failures = [test for test in report["tests"] if test["outcome"] == "failed"]
    if not failures:
        lines.append("无失败用例。")
    for test in failures:
        lines.extend([f"### `{test['nodeid']}`", ""])
        message = test["message"] or "未提供错误信息"
        lines.extend(f"    {line}" for line in message.splitlines())
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _write_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(path)


class ResultCollector:
    """Collect test outcomes without changing pytest's normal reporting."""

    def __init__(
        self,
        output: Path | None,
        *,
        markdown_output: Path | None = None,
        test_mode: str = "offline",
    ) -> None:
        if output is None and markdown_output is None:
            raise ValueError("至少需要一个报告输出路径")
        self.output = output
        self.markdown_output = markdown_output
        self.test_mode = test_mode
        self.started_at = datetime.now(timezone.utc).isoformat()
        self.tests: dict[str, dict] = {}

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(self, item: pytest.Item, call: object):
        report = (yield).get_result()
        entry = self.tests.setdefault(
            report.nodeid,
            {
                "nodeid": report.nodeid,
                "name": item.name,
                "outcome": "passed",
                "duration": 0.0,
                "message": "",
            },
        )
        entry["duration"] += report.duration
        if report.when == "call" or report.failed or report.skipped:
            if _OUTCOME_PRIORITY[report.outcome] >= _OUTCOME_PRIORITY[entry["outcome"]]:
                entry["outcome"] = report.outcome
                if report.longrepr and (report.failed or report.skipped):
                    entry["message"] = str(report.longrepr)[:6000]

    def pytest_sessionfinish(self, session: pytest.Session, exitstatus: int) -> None:
        tests = list(self.tests.values())
        for test in tests:
            test["duration"] = round(test["duration"], 4)
        payload = build_report(
            tests,
            exitstatus=int(exitstatus),
            test_mode=self.test_mode,
            started_at=self.started_at,
        )
        if self.output is not None:
            _write_atomic(
                self.output,
                json.dumps(payload, ensure_ascii=False, indent=2),
            )
        if self.markdown_output is not None:
            _write_atomic(self.markdown_output, render_markdown(payload))
