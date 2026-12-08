"""Report-generator adapter and run-archive regression tests."""

from __future__ import annotations

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from pathlib import Path

import pytest

from integrations import archive_results
from integrations.archive_results import ArchiveError, archive_payload
from integrations.report_adapter import (
    ReportAdapterError,
    adapt_results,
    default_target,
)

pytestmark = pytest.mark.unit

TARGET = "ollama:deepseek-r1:8b@http://127.0.0.1:11434"


def make_payload(**overrides) -> dict:
    payload = {
        "run_id": "run-1",
        "finished_at": "2026-10-30T12:00:10+00:00",
        "exit_status": 1,
        "summary": {
            "total": 2,
            "passed": 1,
            "failed": 1,
            "errors": 0,
            "skipped": 0,
            "collection_errors": 0,
            "duration": 1.5,
        },
        "tests": [
            {
                "nodeid": "tests/test_api.py::test_ok[addition]",
                "name": "test_ok[addition]",
                "outcome": "passed",
                "duration": 0.25,
                "message": "",
            },
            {
                "nodeid": "tests/test_api.py::test_bad",
                "name": "test_bad",
                "outcome": "failed",
                "duration": 1.25,
                "message": "assert failed",
            },
        ],
    }
    payload.update(overrides)
    return payload


def test_adapt_results_maps_fields_and_units():
    adapted = adapt_results(make_payload(), target=TARGET)

    assert adapted.warnings == ()
    assert adapted.payload["schema_version"] == "1.0"
    assert adapted.payload["run_id"] == "run-1"
    assert adapted.payload["target"] == TARGET
    assert adapted.payload["started_at"] == "2026-10-30T12:00:08.500000+00:00"
    assert adapted.payload["finished_at"] == "2026-10-30T12:00:10+00:00"

    passed, failed = adapted.payload["results"]
    assert passed == {
        "case_id": "tests/test_api.py::test_ok[addition]",
        "title": "test_ok[addition]",
        "category": "tests/test_api.py",
        "status": "passed",
        "duration_ms": 250.0,
        "error_code": None,
        "error_message": None,
    }
    assert failed["status"] == "failed"
    assert failed["duration_ms"] == 1250.0
    assert failed["error_message"] == "assert failed"


def test_adapt_results_rejects_invalid_core_payload():
    with pytest.raises(ReportAdapterError, match="核心结果无效"):
        adapt_results({"run_id": "x"}, target=TARGET)


def test_adapt_results_rejects_empty_run_id():
    payload = make_payload(run_id="")
    payload["summary"]["total"] = 0
    payload["summary"]["passed"] = 0
    payload["summary"]["failed"] = 0
    payload["tests"] = []
    with pytest.raises(ReportAdapterError, match="run_id 为空"):
        adapt_results(payload, target=TARGET)


def test_adapt_results_rejects_empty_target():
    with pytest.raises(ReportAdapterError, match="target 不能为空"):
        adapt_results(make_payload(), target="  ")


def test_adapt_results_synthesises_collection_error_case():
    payload = make_payload(
        exit_status=2,
        summary={
            "total": 0,
            "passed": 0,
            "failed": 0,
            "errors": 0,
            "skipped": 0,
            "collection_errors": 1,
            "duration": 0.0,
        },
        tests=[],
    )
    adapted = adapt_results(payload, target=TARGET)

    assert len(adapted.payload["results"]) == 1
    case = adapted.payload["results"][0]
    assert case["case_id"] == "COLLECTION-ERROR"
    assert case["status"] == "error"
    assert case["error_code"] == "COLLECTION_ERROR"
    assert adapted.warnings and "收集错误" in adapted.warnings[0]


def test_adapt_results_keeps_partial_collection_failure():
    payload = make_payload()
    payload["summary"]["collection_errors"] = 2
    payload["tests"][1].update(
        nodeid="COLLECTION-ERROR", outcome="passed", message=""
    )
    payload["summary"].update(passed=2, failed=0)

    adapted = adapt_results(payload, target=TARGET)

    assert [item["status"] for item in adapted.payload["results"]] == [
        "passed", "passed", "error",
    ]
    first, second, failure = adapted.payload["results"]
    assert first["case_id"] == payload["tests"][0]["nodeid"]
    assert second["case_id"] == "COLLECTION-ERROR"
    assert failure["case_id"].startswith("COLLECTION-ERROR-")
    assert len({result["case_id"] for result in (first, second, failure)}) == 3
    assert failure["error_code"] == "COLLECTION_ERROR"
    assert "2 项" in failure["error_message"]
    assert adapted.warnings and "收集错误" in adapted.warnings[0]


def test_adapt_results_synthesises_no_tests_case():
    payload = make_payload(
        exit_status=5,
        summary={
            "total": 0,
            "passed": 0,
            "failed": 0,
            "errors": 0,
            "skipped": 0,
            "collection_errors": 0,
            "duration": 0.0,
        },
        tests=[],
    )
    adapted = adapt_results(payload, target=TARGET)
    assert adapted.payload["results"][0]["case_id"] == "NO-TESTS"
    assert adapted.payload["results"][0]["status"] == "error"


def test_adapt_results_keeps_explicit_started_at():
    adapted = adapt_results(
        make_payload(), target=TARGET, started_at="2026-10-30T12:00:00+00:00"
    )
    assert adapted.payload["started_at"] == "2026-10-30T12:00:00+00:00"


def test_adapt_results_warns_when_finished_at_is_not_iso():
    adapted = adapt_results(make_payload(finished_at="not-a-time"), target=TARGET)
    assert adapted.payload["started_at"] == "not-a-time"
    assert adapted.warnings and "无法解析" in adapted.warnings[0]


def test_default_target_reads_core_config():
    target = default_target()
    assert target.startswith("ollama:")
    assert "@" in target


def test_archive_payload_is_collision_safe(tmp_path):
    payload = make_payload()
    first = archive_payload(payload, tmp_path)
    second = archive_payload(payload, tmp_path)

    assert first != second
    assert first.name.endswith("_run-1.json")
    assert second.name.endswith("_run-1-1.json")
    assert json.loads(first.read_text(encoding="utf-8")) == payload


def test_archive_payload_keeps_run_id_with_fractional_finished_at(tmp_path):
    path = archive_payload(
        make_payload(finished_at="2026-10-30T12:00:10.643781+00:00"), tmp_path
    )
    assert "run-1" in path.name
    assert path.suffix == ".json"
    assert path.read_text(encoding="utf-8")


def test_archive_payload_rejects_invalid_result(tmp_path):
    with pytest.raises(ArchiveError, match="核心结果无效"):
        archive_payload({"run_id": "x"}, tmp_path)


def test_archive_payload_does_not_overwrite_existing_file(tmp_path):
    payload = make_payload()
    first = archive_payload(payload, tmp_path)
    original = first.read_text(encoding="utf-8")
    archive_payload(make_payload(run_id="run-1"), tmp_path)
    assert first.read_text(encoding="utf-8") == original


def test_archive_payload_keeps_all_same_name_concurrent_entries(tmp_path):
    existing = archive_payload(make_payload(run_tag="pre-existing"), tmp_path)
    run_count = 12
    all_ready = Barrier(run_count)

    def archive_one(run_tag):
        all_ready.wait(timeout=5)
        return archive_payload(make_payload(run_tag=run_tag), tmp_path)

    with ThreadPoolExecutor(max_workers=run_count) as workers:
        paths = list(workers.map(archive_one, range(run_count)))

    assert existing not in paths
    assert len(set(paths)) == run_count
    assert {p for p in tmp_path.iterdir()} == {existing, *paths}
    assert json.loads(existing.read_text(encoding="utf-8"))["run_tag"] == "pre-existing"
    assert {
        json.loads(path.read_text(encoding="utf-8"))["run_tag"] for path in paths
    } == set(range(run_count))


def test_archive_payload_cleans_temporary_file_if_publication_fails(
    tmp_path, monkeypatch
):
    def cannot_publish(temporary, path):
        assert temporary.is_file()
        assert not path.exists()
        raise PermissionError("fixture publication denied")

    monkeypatch.setattr(archive_results, "_publish_without_overwrite", cannot_publish)
    with pytest.raises(ArchiveError, match="无法安全写入归档"):
        archive_payload(make_payload(), tmp_path)

    assert list(tmp_path.iterdir()) == []


def test_report_generator_contract_when_available(monkeypatch):
    source = os.environ.get("REPORT_GENERATOR_SRC")
    if not source or not Path(source).is_dir():
        pytest.skip("REPORT_GENERATOR_SRC 未设置；跳过外部契约验证")
    pytest.importorskip("pydantic")

    package_root = Path(source) / "src"
    monkeypatch.syspath_prepend(str(package_root if package_root.is_dir() else source))
    sys.modules.pop("report_generator", None)
    sys.modules.pop("report_generator.loader", None)
    from report_generator.loader import RunResult  # type: ignore[import-not-found]

    adapted = adapt_results(make_payload(), target=TARGET)
    RunResult.model_validate(adapted.payload)
