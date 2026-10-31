"""Structured pytest result collection tests."""

from __future__ import annotations

import json
import os
from types import SimpleNamespace

import pytest

from app.result_plugin import ResultCollector
from app.results import results_validation_error

pytest_plugins = ["pytester"]
pytestmark = pytest.mark.unit


def run_with_results(pytester: pytest.Pytester, source: str):
    output = pytester.path / "results.json"
    test_path = pytester.makepyfile(source)
    previous_run_id = os.environ.get("LATC_RUN_ID")
    os.environ["LATC_RUN_ID"] = "test-run"
    try:
        result = pytester.runpytest(
            "-o",
            "addopts=",
            "-p",
            "app.result_plugin",
            f"--results-json={output}",
            str(test_path),
        )
    finally:
        if previous_run_id is None:
            os.environ.pop("LATC_RUN_ID", None)
        else:
            os.environ["LATC_RUN_ID"] = previous_run_id
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["run_id"] == "test-run"
    assert results_validation_error(payload) is None
    return result, payload


def assert_counts(
    payload: dict,
    *,
    total: int,
    passed: int,
    failed: int,
    skipped: int,
    errors: int = 0,
    collection_errors: int = 0,
):
    summary = payload["summary"]
    assert {
        "total": summary["total"],
        "passed": summary["passed"],
        "failed": summary["failed"],
        "errors": summary["errors"],
        "skipped": summary["skipped"],
        "collection_errors": summary["collection_errors"],
    } == {
        "total": total,
        "passed": passed,
        "failed": failed,
        "errors": errors,
        "skipped": skipped,
        "collection_errors": collection_errors,
    }
    assert summary["duration"] == round(
        sum(test["duration"] for test in payload["tests"]), 3
    )


def test_passing_test_is_counted_as_passed(pytester: pytest.Pytester):
    result, payload = run_with_results(pytester, "def test_ok(): assert True")

    assert result.ret == pytest.ExitCode.OK
    assert result.parseoutcomes()["passed"] == 1
    assert payload["exit_status"] == pytest.ExitCode.OK
    assert_counts(payload, total=1, passed=1, failed=0, skipped=0)
    assert payload["tests"][0]["outcome"] == "passed"


def test_setup_failure_is_not_counted_as_passed(pytester: pytest.Pytester):
    result, payload = run_with_results(
        pytester,
        """
        import pytest

        @pytest.fixture
        def broken_fixture():
            raise RuntimeError("setup exploded")

        def test_broken_setup(broken_fixture):
            pass
        """,
    )

    assert result.ret == pytest.ExitCode.TESTS_FAILED
    assert result.parseoutcomes()["errors"] == 1
    assert payload["exit_status"] == pytest.ExitCode.TESTS_FAILED
    assert_counts(payload, total=1, passed=0, failed=0, errors=1, skipped=0)
    assert payload["tests"][0]["outcome"] == "error"
    assert "setup exploded" in payload["tests"][0]["message"]


def test_setup_skip_is_counted_as_skipped(pytester: pytest.Pytester):
    result, payload = run_with_results(
        pytester,
        """
        import pytest

        @pytest.fixture
        def skipped_fixture():
            pytest.skip("skip during setup")

        def test_skipped_setup(skipped_fixture):
            raise AssertionError("call must not run")
        """,
    )

    assert result.ret == pytest.ExitCode.OK
    assert result.parseoutcomes()["skipped"] == 1
    assert payload["exit_status"] == pytest.ExitCode.OK
    assert_counts(payload, total=1, passed=0, failed=0, skipped=1)
    assert payload["tests"][0]["outcome"] == "skipped"


def test_call_failure_is_counted_as_failed(pytester: pytest.Pytester):
    result, payload = run_with_results(
        pytester, 'def test_fails(): raise AssertionError("call exploded")'
    )

    assert result.ret == pytest.ExitCode.TESTS_FAILED
    assert result.parseoutcomes()["failed"] == 1
    assert payload["exit_status"] == pytest.ExitCode.TESTS_FAILED
    assert_counts(payload, total=1, passed=0, failed=1, skipped=0)
    assert payload["tests"][0]["outcome"] == "failed"
    assert "call exploded" in payload["tests"][0]["message"]


def test_teardown_failure_makes_passed_call_fail(pytester: pytest.Pytester):
    pytester.makeconftest(
        """
        import pytest

        @pytest.fixture
        def broken_teardown():
            yield
            raise RuntimeError("teardown exploded")
        """
    )
    result, payload = run_with_results(
        pytester,
        """
        def test_passes_call_then_fails_teardown(broken_teardown):
            pass
        """,
    )

    assert result.ret == pytest.ExitCode.TESTS_FAILED
    assert result.parseoutcomes()["errors"] == 1
    assert payload["exit_status"] == pytest.ExitCode.TESTS_FAILED
    assert_counts(payload, total=1, passed=0, failed=0, errors=1, skipped=0)
    assert payload["tests"][0]["outcome"] == "error"
    assert "teardown exploded" in payload["tests"][0]["message"]


def test_later_skip_does_not_hide_call_failure(pytester: pytest.Pytester):
    pytester.makeconftest(
        """
        import pytest

        def pytest_runtest_teardown(item, nextitem):
            pytest.skip("skip after a failed call")
        """
    )
    result, payload = run_with_results(
        pytester,
        'def test_fails_before_teardown(): raise AssertionError("call failed")',
    )

    assert result.ret == pytest.ExitCode.TESTS_FAILED
    terminal_counts = result.parseoutcomes()
    assert terminal_counts["failed"] == 1
    assert terminal_counts["skipped"] == 1
    assert payload["exit_status"] == pytest.ExitCode.TESTS_FAILED
    assert_counts(payload, total=1, passed=0, failed=1, skipped=0)
    assert payload["tests"][0]["outcome"] == "failed"
    assert "call failed" in payload["tests"][0]["message"]


def test_multiple_test_outcomes_are_aggregated(pytester: pytest.Pytester):
    result, payload = run_with_results(
        pytester,
        """
        import pytest

        def test_passes():
            pass

        def test_fails():
            assert False

        def test_skips():
            pytest.skip("not applicable")
        """,
    )

    assert result.ret == pytest.ExitCode.TESTS_FAILED
    terminal_counts = result.parseoutcomes()
    assert terminal_counts["passed"] == 1
    assert terminal_counts["failed"] == 1
    assert terminal_counts["skipped"] == 1
    assert payload["exit_status"] == pytest.ExitCode.TESTS_FAILED
    assert_counts(payload, total=3, passed=1, failed=1, skipped=1)


def test_empty_session_has_valid_summary_and_exit_status(pytester: pytest.Pytester):
    result, payload = run_with_results(pytester, "")

    assert result.ret == pytest.ExitCode.NO_TESTS_COLLECTED
    assert payload["exit_status"] == pytest.ExitCode.NO_TESTS_COLLECTED
    assert payload["tests"] == []
    assert_counts(payload, total=0, passed=0, failed=0, skipped=0)
    assert payload["summary"]["duration"] == 0


def test_collection_error_is_counted_separately(pytester: pytest.Pytester):
    result, payload = run_with_results(pytester, "def test_broken(:\n    pass")

    assert result.ret == pytest.ExitCode.INTERRUPTED
    assert payload["tests"] == []
    assert_counts(
        payload,
        total=0,
        passed=0,
        failed=0,
        skipped=0,
        errors=0,
        collection_errors=1,
    )


def test_json_is_written_as_utf8_without_ascii_escaping(pytester: pytest.Pytester):
    output = pytester.path / "nested" / "结果.json"
    test_path = pytester.makepyfile("def test_中文结果(): pass")
    result = pytester.runpytest(
        "-o",
        "addopts=",
        "-p",
        "app.result_plugin",
        f"--results-json={output}",
        str(test_path),
    )

    assert result.ret == pytest.ExitCode.OK
    raw = output.read_bytes().decode("utf-8")
    assert "test_中文结果" in raw
    payload = json.loads(raw)
    assert payload["tests"][0]["name"] == "test_中文结果"


def test_duration_accumulates_all_test_phases(tmp_path):
    collector = ResultCollector(tmp_path / "results.json")
    item = SimpleNamespace(name="test_duration")

    for when, duration in [
        ("setup", 0.11111),
        ("call", 0.22222),
        ("teardown", 0.33333),
    ]:
        report = SimpleNamespace(
            nodeid="test_duration.py::test_duration",
            when=when,
            outcome="passed",
            duration=duration,
            failed=False,
            skipped=False,
            longrepr=None,
        )
        hook = collector.pytest_runtest_makereport(item, call=object())
        next(hook)
        hook_result = SimpleNamespace(get_result=lambda: report)
        with pytest.raises(StopIteration):
            hook.send(hook_result)

    collector.pytest_sessionfinish(SimpleNamespace(), pytest.ExitCode.OK)
    payload = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))

    assert payload["tests"][0]["duration"] == 0.6667
    assert payload["summary"]["duration"] == 0.667
