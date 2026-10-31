"""Small pytest plugin that writes structured results for the web console."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from .results import build_results_payload

_OUTCOME_PRIORITY = {"passed": 0, "skipped": 1, "error": 2, "failed": 3}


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
        self.collection_errors: list[str] = []

    def pytest_collectreport(self, report: object) -> None:
        if getattr(report, "failed", False):
            longrepr = getattr(report, "longrepr", None)
            self.collection_errors.append(str(longrepr)[:6000] if longrepr else "")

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
        if report.failed:
            phase_outcome = "failed" if report.when == "call" else "error"
        elif report.skipped:
            phase_outcome = "skipped"
        else:
            phase_outcome = "passed"
        should_update = report.when == "call" or phase_outcome != "passed"
        if (
            should_update
            and _OUTCOME_PRIORITY[phase_outcome] >= _OUTCOME_PRIORITY[entry["outcome"]]
        ):
            entry["outcome"] = phase_outcome
            if report.longrepr and phase_outcome in {"failed", "error", "skipped"}:
                entry["message"] = str(report.longrepr)[:6000]

    def pytest_sessionfinish(self, session: pytest.Session, exitstatus: int) -> None:
        tests = list(self.tests.values())
        for test in tests:
            test["duration"] = round(test["duration"], 4)
        payload = build_results_payload(
            run_id=os.environ.get("LATC_RUN_ID", ""),
            exit_status=exitstatus,
            tests=tests,
            collection_errors=self.collection_errors,
        )
        self.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.output.with_suffix(self.output.suffix + ".tmp")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        temporary.replace(self.output)
