"""Small pytest plugin that writes structured results for the web console."""

from __future__ import annotations

import json
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import pytest


_OUTCOME_PRIORITY = {"passed": 0, "skipped": 1, "failed": 2}


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--results-json", help="将逐项测试结果写入指定 JSON 文件")


def pytest_configure(config: pytest.Config) -> None:
    output = config.getoption("--results-json")
    if output:
        config.pluginmanager.register(ResultCollector(Path(output)), "result-collector")


class ResultCollector:
    """Collect test outcomes without changing pytest's normal reporting."""

    def __init__(self, output: Path) -> None:
        self.output = output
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
        counts = Counter(test["outcome"] for test in tests)
        for test in tests:
            test["duration"] = round(test["duration"], 4)
        payload = {
            "run_id": os.environ.get("LATC_RUN_ID", ""),
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "exit_status": int(exitstatus),
            "summary": {
                "total": len(tests),
                "passed": counts.get("passed", 0),
                "failed": counts.get("failed", 0),
                "skipped": counts.get("skipped", 0),
                "duration": round(sum(test["duration"] for test in tests), 3),
            },
            "tests": tests,
        }
        self.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.output.with_suffix(self.output.suffix + ".tmp")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        temporary.replace(self.output)
