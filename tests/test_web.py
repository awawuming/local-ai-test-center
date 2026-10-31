"""Web console command construction, server, and run-manager tests."""

import http.client
import json
import threading
import time
from collections import Counter

import pytest

import app.web as web
from app.config import PROJECT_ROOT
from app.errors import ConfigError
from app.web import ConsoleHandler, ConsoleServer, RunManager, build_pytest_command

pytestmark = pytest.mark.unit


def option_value(command, option):
    return command[command.index(option) + 1]


def test_offline_command_does_not_enable_real_api():
    command = build_pytest_command({"suite": "offline"})
    assert command[1:3] == ["-m", "pytest"]
    assert "--run-api" not in command
    assert "--html=reports/web-report.html" in command
    assert "--results-json=reports/web-results.json" in command


def test_real_api_command_applies_all_web_selections():
    command = build_pytest_command(
        {
            "suite": "api",
            "model": "deepseek-r1:8b",
            "timeout_seconds": 90,
            "case_ids": ["addition", "json_format"],
        }
    )
    assert "--run-api" in command
    assert option_value(command, "--model") == "deepseek-r1:8b"
    assert option_value(command, "--api-timeout") == "90"
    assert command[-2:] == ["-m", "api"]
    selected = [
        command[index + 1]
        for index, value in enumerate(command)
        if value == "--case-id"
    ]
    assert selected == ["addition", "json_format"]


@pytest.mark.parametrize("suite", ["errors", "response"])
def test_marker_suite_uses_matching_marker(suite):
    command = build_pytest_command({"suite": suite})
    assert command[-2:] == ["-m", suite]
    assert "--run-api" not in command


@pytest.mark.parametrize(
    "options",
    [
        None,
        [],
        {"suite": "unknown"},
        {"suite": None},
        {"suite": ["offline"]},
        {"suite": {"name": "offline"}},
        {"suite": 1},
        {"suite": "api", "model": "", "timeout_seconds": 90, "case_ids": ["addition"]},
        {"suite": "api", "model": "m", "timeout_seconds": 0, "case_ids": ["addition"]},
        {
            "suite": "api",
            "model": "m",
            "timeout_seconds": True,
            "case_ids": ["addition"],
        },
        {"suite": "api", "model": "m", "timeout_seconds": 90, "case_ids": []},
        {"suite": "api", "model": "m", "timeout_seconds": 90, "case_ids": ["unknown"]},
        {
            "suite": "api",
            "model": "m",
            "timeout_seconds": 90,
            "case_ids": ["addition", "addition"],
        },
        {"suite": "api", "model": "m", "timeout_seconds": 90, "case_ids": [1]},
    ],
)
def test_invalid_web_selection_is_rejected(options):
    with pytest.raises(ValueError):
        build_pytest_command(options)


def test_web_assets_and_launcher_exist():
    for relative_path in [
        "web/index.html",
        "web/styles.css",
        "web/app.js",
        "web/favicon.svg",
        "启动测试中心.bat",
    ]:
        assert (PROJECT_ROOT / relative_path).is_file(), relative_path


class StubManager:
    def __init__(self, state=None, error=None):
        self.state = state or {
            "run_id": "stub-run",
            "suite": "offline",
            "status": "idle",
            "output": "",
            "results": None,
            "returncode": None,
            "elapsed": 0.0,
        }
        self.error = error
        self.calls = []

    def snapshot(self):
        return dict(self.state)

    def start(self, command, suite):
        if self.error is not None:
            raise self.error
        self.calls.append((command, suite))
        return {"run_id": "stub-run", "suite": suite, "status": "running"}


class FakeProcess:
    """Scripted stand-in for subprocess.Popen.

    ``wait_sequence`` is the exact script for ``wait()``: each entry is an int
    to return or an exception to raise. When provided, a ``wait()`` call beyond
    the script raises AssertionError so an unexpected call is not silently
    masked by ``returncode``. ``running``/``poll_error`` script ``poll()``;
    ``terminate_error``/``kill_error`` script their respective calls.
    """

    def __init__(
        self,
        lines=(),
        returncode=0,
        *,
        running=False,
        poll_error=None,
        wait_sequence=None,
        terminate_error=None,
        kill_error=None,
    ):
        self.stdout = list(lines)
        self.returncode = returncode
        self.running = running
        self.poll_error = poll_error
        self.wait_sequence = list(wait_sequence) if wait_sequence is not None else None
        self.terminate_error = terminate_error
        self.kill_error = kill_error
        self.terminated = False
        self.killed = False
        self.wait_calls = []

    def poll(self):
        if self.poll_error is not None:
            raise self.poll_error
        return None if self.running else self.returncode

    def wait(self, timeout=None):
        self.wait_calls.append(timeout)
        if self.wait_sequence is None:
            return self.returncode
        if not self.wait_sequence:
            raise AssertionError(f"unexpected wait() call #{len(self.wait_calls)}")
        outcome = self.wait_sequence.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def terminate(self):
        self.terminated = True
        if self.terminate_error is not None:
            raise self.terminate_error

    def kill(self):
        self.killed = True
        if self.kill_error is not None:
            raise self.kill_error


class RaisingStdout:
    """Iterable that yields each line then raises, simulating a read failure."""

    def __init__(self, lines, error):
        self._lines = list(lines)
        self._error = error

    def __iter__(self):
        for line in self._lines:
            yield line
        raise self._error


def http_request(server, method, path, body=None, content_type=None, headers=None):
    connection = http.client.HTTPConnection(
        "127.0.0.1", server.server_address[1], timeout=5
    )
    request_headers = dict(headers or {})
    if content_type is not None:
        request_headers["Content-Type"] = content_type
    if body is not None and not isinstance(body, (bytes, bytearray)):
        body = json.dumps(body).encode("utf-8")
    try:
        connection.request(method, path, body=body, headers=request_headers)
        response = connection.getresponse()
        response_headers = {
            name.lower(): value for name, value in response.getheaders()
        }
        return response.status, response_headers, response.read()
    finally:
        connection.close()


@pytest.fixture
def console_server(monkeypatch):
    monkeypatch.setattr(ConsoleHandler, "log_message", lambda *args, **kwargs: None)
    server = ConsoleServer(("127.0.0.1", 0))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        assert not thread.is_alive()


def make_running_manager(run_id="run-1"):
    manager = RunManager()
    manager._state.update(
        {
            "run_id": run_id,
            "suite": "offline",
            "status": "running",
            "output": "",
            "results": None,
            "returncode": None,
            "elapsed": 0.0,
        }
    )
    manager._started_monotonic = time.monotonic()
    return manager


def test_status_endpoint_returns_manager_snapshot(console_server):
    console_server.manager = StubManager()

    status, _, body = http_request(console_server, "GET", "/api/status")

    assert status == 200
    assert json.loads(body)["run_id"] == "stub-run"


def test_bootstrap_includes_current_run(console_server, monkeypatch):
    console_server.manager = StubManager()
    monkeypatch.setattr(
        web,
        "get_bootstrap",
        lambda: {"config": {"model": "test"}, "cases": [], "ollama": {"online": False}},
    )

    status, _, body = http_request(console_server, "GET", "/api/bootstrap")

    assert status == 200
    data = json.loads(body)
    assert data["config"]["model"] == "test"
    assert data["run"]["status"] == "idle"


def test_static_allowlist_serves_index_and_rejects_unknown_paths(console_server):
    status, headers, body = http_request(console_server, "GET", "/")
    assert status == 200
    assert headers["content-type"] == "text/html; charset=utf-8"
    assert headers["x-frame-options"] == "DENY"
    assert body == (web.STATIC_DIR / "index.html").read_bytes()

    status, _, body = http_request(console_server, "GET", "/../app/web.py")
    assert status == 404
    assert json.loads(body)["error"]


def test_missing_report_returns_404(console_server, monkeypatch, tmp_path):
    monkeypatch.setattr(web, "REPORT_PATH", tmp_path / "missing-report.html")

    status, _, body = http_request(console_server, "GET", "/report")

    assert status == 404
    assert "报告尚未生成" in json.loads(body)["error"]


def test_report_response_has_restrictive_security_headers(
    console_server, monkeypatch, tmp_path
):
    report_path = tmp_path / "report.html"
    report_path.write_text("<html><body>report</body></html>", encoding="utf-8")
    monkeypatch.setattr(web, "REPORT_PATH", report_path)

    status, headers, body = http_request(console_server, "GET", "/report")

    assert status == 200
    assert headers["content-type"] == "text/html; charset=utf-8"
    assert headers["x-frame-options"] == "DENY"
    assert "connect-src 'none'" in headers["content-security-policy"]
    assert "form-action 'none'" in headers["content-security-policy"]
    assert body == report_path.read_bytes()


def test_run_endpoint_starts_offline_command(console_server):
    manager = StubManager()
    console_server.manager = manager

    status, _, body = http_request(
        console_server,
        "POST",
        "/api/run",
        {"suite": "offline"},
        "application/json",
    )

    assert status == 202
    assert json.loads(body)["status"] == "running"
    command, suite = manager.calls[0]
    assert suite == "offline"
    assert command[1:3] == ["-m", "pytest"]
    assert "--run-api" not in command


@pytest.mark.parametrize(
    ("body", "content_type"),
    [
        (b"{", "application/json"),
        (b"{}", "text/plain"),
        (b"", "application/json"),
    ],
)
def test_run_endpoint_rejects_invalid_request_body(console_server, body, content_type):
    console_server.manager = StubManager()

    status, _, payload = http_request(
        console_server, "POST", "/api/run", body, content_type
    )

    assert status == 400
    assert json.loads(payload)["error"]


@pytest.mark.parametrize("suite", [["offline"], {"name": "offline"}])
def test_run_endpoint_rejects_unhashable_suite(console_server, suite):
    manager = StubManager()
    console_server.manager = manager

    status, _, body = http_request(
        console_server,
        "POST",
        "/api/run",
        {"suite": suite},
        "application/json",
    )

    assert status == 400
    assert "未知测试范围" in json.loads(body)["error"]
    assert manager.calls == []


def test_run_endpoint_rejects_non_object_json(console_server):
    console_server.manager = StubManager()

    status, _, body = http_request(
        console_server,
        "POST",
        "/api/run",
        [],
        "application/json",
    )

    assert status == 400
    assert "JSON 对象" in json.loads(body)["error"]


def test_run_endpoint_returns_conflict_when_busy(console_server):
    console_server.manager = StubManager(error=RuntimeError("已有测试正在运行"))

    status, _, body = http_request(
        console_server,
        "POST",
        "/api/run",
        {"suite": "offline"},
        "application/json",
    )

    assert status == 409
    assert "已有测试正在运行" in json.loads(body)["error"]


def test_run_endpoint_reports_config_error(console_server):
    console_server.manager = StubManager(error=ConfigError("配置无效"))

    status, _, body = http_request(
        console_server,
        "POST",
        "/api/run",
        {"suite": "offline"},
        "application/json",
    )

    assert status == 500
    assert "配置无效" in json.loads(body)["error"]


def test_unknown_post_path_returns_404_after_reading_body(console_server):
    status, _, body = http_request(
        console_server,
        "POST",
        "/api/unknown",
        {"suite": "offline"},
        "application/json",
    )

    assert status == 404
    assert json.loads(body)["error"] == "接口不存在"


def test_non_local_host_is_rejected(console_server):
    console_server.manager = StubManager()

    status, _, body = http_request(
        console_server,
        "GET",
        "/api/status",
        headers={"Host": "attacker.example"},
    )

    assert status == 403
    assert "仅允许本地访问" in json.loads(body)["error"]


def test_cross_origin_post_is_rejected(console_server):
    manager = StubManager()
    console_server.manager = manager

    status, _, body = http_request(
        console_server,
        "POST",
        "/api/run",
        {"suite": "offline"},
        "application/json",
        headers={"Origin": "http://attacker.example"},
    )

    assert status == 403
    assert "跨站请求" in json.loads(body)["error"]
    assert manager.calls == []


def test_same_origin_post_is_allowed(console_server):
    manager = StubManager()
    console_server.manager = manager
    origin = f"http://127.0.0.1:{console_server.server_address[1]}"

    status, _, body = http_request(
        console_server,
        "POST",
        "/api/run",
        {"suite": "offline"},
        "application/json",
        headers={"Origin": origin},
    )

    assert status == 202
    assert json.loads(body)["status"] == "running"
    assert len(manager.calls) == 1


def test_start_rejects_second_run():
    manager = RunManager()
    manager._state["status"] = "running"

    with pytest.raises(RuntimeError, match="已有测试正在运行"):
        manager.start(["python", "-m", "pytest"], "offline")


def test_start_creates_run_state_and_starts_worker(monkeypatch):
    started = {}

    class FakeThread:
        def __init__(self, target, args, name, daemon):
            started.update(target=target, args=args, name=name, daemon=daemon)

        def start(self):
            started["started"] = True

    monkeypatch.setattr(web.threading, "Thread", FakeThread)
    manager = RunManager()

    state = manager.start(["python", "-m", "pytest"], "offline")

    assert state["status"] == "running"
    assert state["suite"] == "offline"
    assert len(state["run_id"]) == 32
    assert started["started"] is True
    assert started["args"][1] == state["run_id"]


def make_result_test(nodeid, outcome="passed", duration=0.01, message=""):
    return {
        "nodeid": nodeid,
        "name": nodeid.rsplit("::", 1)[-1],
        "outcome": outcome,
        "duration": duration,
        "message": message,
    }


def valid_payload(
    run_id="run-1",
    exit_status=0,
    outcomes=("passed",),
    collection_errors=0,
):
    tests = [
        make_result_test(f"tests/test_demo.py::test_{outcome}_{index}", outcome)
        for index, outcome in enumerate(outcomes)
    ]
    counts = Counter(test["outcome"] for test in tests)
    return {
        "run_id": run_id,
        "finished_at": "2026-10-30T00:00:00+00:00",
        "exit_status": exit_status,
        "summary": {
            "total": len(tests),
            "passed": counts["passed"],
            "failed": counts["failed"],
            "errors": counts["error"],
            "skipped": counts["skipped"],
            "collection_errors": collection_errors,
            "duration": round(sum(test["duration"] for test in tests), 3),
        },
        "tests": tests,
    }


_MISSING = object()


def _write_results(results_path, payload=_MISSING, raw=None):
    if raw is not None:
        if isinstance(raw, bytes):
            results_path.write_bytes(raw)
        else:
            results_path.write_text(raw, encoding="utf-8")
    elif payload is not _MISSING:
        results_path.write_text(json.dumps(payload), encoding="utf-8")


def execute_with_process(
    monkeypatch,
    tmp_path,
    process,
    *,
    payload=_MISSING,
    raw=None,
    run_id="run-1",
):
    results_path = tmp_path / "results.json"
    _write_results(results_path, payload, raw)
    monkeypatch.setattr(web.subprocess, "Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr(web, "RESULTS_PATH", results_path)

    manager = make_running_manager(run_id)
    manager._execute(["python", "-m", "pytest"], run_id)
    return manager.snapshot()


def execute_with_results(
    monkeypatch,
    tmp_path,
    *,
    payload=_MISSING,
    raw=None,
    run_id="run-1",
    returncode=0,
):
    return execute_with_process(
        monkeypatch,
        tmp_path,
        FakeProcess(returncode=returncode),
        payload=payload,
        raw=raw,
        run_id=run_id,
    )


def test_execute_reads_matching_results_and_marks_passed(monkeypatch, tmp_path):
    process = FakeProcess(["line one\n", "line two\n"], returncode=0)
    captured = {}

    def fake_popen(*args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return process

    results_path = tmp_path / "results.json"
    results_path.write_text(json.dumps(valid_payload("run-1")), encoding="utf-8")
    monkeypatch.setattr(web.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(web, "RESULTS_PATH", results_path)

    manager = make_running_manager("run-1")
    manager._execute(["python", "-m", "pytest", "--verbose"], "run-1")

    state = manager.snapshot()
    assert state["status"] == "passed"
    assert state["execution_status"] == "completed"
    assert state["result_status"] == "valid"
    assert state["returncode"] == 0
    assert state["results"]["summary"]["passed"] == 1
    assert state["results"]["tests"][0]["name"] == "test_passed_0"
    assert "line one" in state["output"]
    assert "$ python -m pytest --verbose" in state["output"]
    assert captured["kwargs"]["cwd"] == web.PROJECT_ROOT
    assert captured["kwargs"]["env"]["LATC_RUN_ID"] == "run-1"
    assert captured["kwargs"]["encoding"] == "utf-8"


def test_execute_marks_run_with_skipped_tests_as_passed(monkeypatch, tmp_path):
    state = execute_with_results(
        monkeypatch,
        tmp_path,
        payload=valid_payload(outcomes=("passed", "skipped")),
    )

    assert state["status"] == "passed"
    assert state["execution_status"] == "completed"
    assert state["result_status"] == "valid"
    assert state["results"]["summary"]["skipped"] == 1
    assert [test["outcome"] for test in state["results"]["tests"]] == [
        "passed",
        "skipped",
    ]


def test_execute_rejects_results_from_previous_run(monkeypatch, tmp_path):
    state = execute_with_results(
        monkeypatch, tmp_path, payload=valid_payload("other-run")
    )

    assert state["status"] == "failed"
    assert state["execution_status"] == "completed"
    assert state["result_status"] == "stale"
    assert state["results"] is None
    assert "不属于本次运行" in state["output"]


def test_execute_rejects_non_object_results(monkeypatch, tmp_path):
    state = execute_with_results(monkeypatch, tmp_path, payload=[{"run_id": "run-1"}])

    assert state["status"] == "failed"
    assert state["result_status"] == "invalid"
    assert state["results"] is None
    assert "结构化结果格式无效" in state["output"]


def test_execute_handles_corrupt_results(monkeypatch, tmp_path):
    state = execute_with_results(monkeypatch, tmp_path, raw="{")

    assert state["status"] == "failed"
    assert state["result_status"] == "invalid"
    assert state["results"] is None
    assert "读取结构化结果失败" in state["output"]


def test_execute_marks_undecodable_results_unreadable(monkeypatch, tmp_path):
    state = execute_with_results(monkeypatch, tmp_path, raw=b"\xff\xfe\x00")

    assert state["status"] == "failed"
    assert state["result_status"] == "unreadable"
    assert state["results"] is None
    assert "读取结构化结果失败" in state["output"]


def test_execute_reports_missing_results_file(monkeypatch, tmp_path):
    state = execute_with_results(monkeypatch, tmp_path)

    assert state["status"] == "failed"
    assert state["execution_status"] == "completed"
    assert state["result_status"] == "missing"
    assert state["results"] is None
    assert "未生成结构化结果文件" in state["output"]


def test_execute_marks_nonzero_exit_as_failed(monkeypatch, tmp_path):
    state = execute_with_results(
        monkeypatch,
        tmp_path,
        payload=valid_payload(exit_status=1, outcomes=("failed",)),
        returncode=1,
    )

    assert state["status"] == "failed"
    assert state["execution_status"] == "completed"
    assert state["result_status"] == "valid"
    assert state["returncode"] == 1
    assert state["results"]["summary"]["failed"] == 1


def test_execute_rejects_exit_status_mismatch(monkeypatch, tmp_path):
    state = execute_with_results(
        monkeypatch,
        tmp_path,
        payload=valid_payload(exit_status=1, outcomes=("failed",)),
        returncode=0,
    )

    assert state["status"] == "failed"
    assert state["result_status"] == "valid"
    assert "不一致" in state["output"]


def test_execute_rejects_failed_summary_even_with_zero_exit(monkeypatch, tmp_path):
    state = execute_with_results(
        monkeypatch,
        tmp_path,
        payload=valid_payload(exit_status=0, outcomes=("failed",)),
        returncode=0,
    )

    assert state["status"] == "failed"
    assert state["result_status"] == "valid"
    assert "不判定为通过" in state["output"]


def test_execute_rejects_execution_errors_even_with_zero_exit(monkeypatch, tmp_path):
    state = execute_with_results(
        monkeypatch,
        tmp_path,
        payload=valid_payload(exit_status=0, outcomes=("error",)),
        returncode=0,
    )

    assert state["status"] == "failed"
    assert state["result_status"] == "valid"
    assert state["results"]["summary"]["errors"] == 1
    assert "执行错误" in state["output"]
    assert "不判定为通过" in state["output"]


def test_execute_rejects_collection_errors_even_with_zero_exit(monkeypatch, tmp_path):
    state = execute_with_results(
        monkeypatch,
        tmp_path,
        payload=valid_payload(exit_status=0, outcomes=(), collection_errors=1),
        returncode=0,
    )

    assert state["status"] == "failed"
    assert state["result_status"] == "valid"
    assert state["results"]["summary"]["failed"] == 0
    assert state["results"]["summary"]["collection_errors"] == 1
    assert "测试收集阶段失败" in state["output"]
    assert "不判定为通过" in state["output"]


def _mutated(mutator, **kwargs):
    payload = valid_payload("run-1", **kwargs)
    mutator(payload)
    return payload


INVALID_RESULT_CASES = {
    "missing-finished-at": lambda: _mutated(lambda p: p.pop("finished_at")),
    "empty-run-id": lambda: _mutated(lambda p: p.update(run_id="")),
    "missing-summary-field": lambda: _mutated(lambda p: p["summary"].pop("skipped")),
    "missing-errors-count": lambda: _mutated(lambda p: p["summary"].pop("errors")),
    "negative-collection-errors": lambda: _mutated(
        lambda p: p["summary"].update(collection_errors=-1)
    ),
    "summary-total-mismatch": lambda: _mutated(lambda p: p["summary"].update(total=2)),
    "test-count-mismatch": lambda: _mutated(
        lambda p: p["tests"].append(make_result_test("tests/test_demo.py::test_extra"))
    ),
    "per-test-count-mismatch": lambda: _mutated(
        lambda p: p["summary"].update(passed=2, failed=0),
        exit_status=1,
        outcomes=("passed", "failed"),
    ),
    "summary-duration-nan": lambda: _mutated(
        lambda p: p["summary"].update(duration=float("nan"))
    ),
    "test-duration-infinity": lambda: _mutated(
        lambda p: p["tests"][0].update(duration=float("inf"))
    ),
    "test-duration-negative": lambda: _mutated(
        lambda p: p["tests"][0].update(duration=-0.1)
    ),
    "test-duration-oversized": lambda: _mutated(
        lambda p: p["tests"][0].update(duration=10**400)
    ),
    "bool-summary-count": lambda: _mutated(lambda p: p["summary"].update(passed=True)),
    "bool-exit-status": lambda: _mutated(lambda p: p.update(exit_status=True)),
    "unknown-outcome": lambda: _mutated(
        lambda p: p["tests"][0].update(outcome="timeout")
    ),
    "non-string-message": lambda: _mutated(
        lambda p: p["tests"][0].update(message=None)
    ),
}


@pytest.mark.parametrize(
    "payload_factory",
    INVALID_RESULT_CASES.values(),
    ids=INVALID_RESULT_CASES.keys(),
)
def test_execute_rejects_invalid_structured_results(
    monkeypatch, tmp_path, payload_factory
):
    state = execute_with_results(monkeypatch, tmp_path, payload=payload_factory())

    assert state["status"] == "failed"
    assert state["execution_status"] == "completed"
    assert state["result_status"] == "invalid"
    assert state["results"] is None
    assert "结构化结果格式无效" in state["output"]


def test_execute_handles_process_start_failure(monkeypatch, tmp_path):
    results_path = tmp_path / "results.json"
    results_path.write_text(json.dumps(valid_payload("run-1")), encoding="utf-8")

    def fail_to_start(*args, **kwargs):
        raise OSError("pytest unavailable")

    monkeypatch.setattr(web.subprocess, "Popen", fail_to_start)
    monkeypatch.setattr(web, "RESULTS_PATH", results_path)

    manager = make_running_manager("run-1")
    manager._execute(["python", "-m", "pytest"], "run-1")

    state = manager.snapshot()
    assert state["status"] == "failed"
    assert state["execution_status"] == "start_failed"
    assert state["result_status"] == "missing"
    assert state["results"] is None
    assert state["returncode"] == -1
    assert "无法启动 pytest：pytest unavailable" in state["output"]
    assert "pytest 未启动" in state["output"]


def test_execute_marks_output_complete_on_clean_stdout(monkeypatch, tmp_path):
    state = execute_with_process(
        monkeypatch,
        tmp_path,
        FakeProcess(["line one\n"], returncode=0),
        payload=valid_payload("run-1"),
    )

    assert state["status"] == "passed"
    assert state["output_status"] == "complete"
    assert "line one" in state["output"]


def test_execute_marks_output_partial_when_stdout_read_fails(monkeypatch, tmp_path):
    process = FakeProcess(returncode=0)
    process.stdout = RaisingStdout(["line one\n"], OSError("pipe broken"))

    state = execute_with_process(monkeypatch, tmp_path, process)

    assert state["output_status"] == "partial"
    assert state["status"] == "failed"
    assert "line one" in state["output"]
    assert "读取测试输出时发生异常" in state["output"]


def test_execute_still_passes_when_stdout_fails_but_results_valid(
    monkeypatch, tmp_path
):
    process = FakeProcess(returncode=0)
    process.stdout = RaisingStdout(["line one\n"], OSError("pipe broken"))

    state = execute_with_process(
        monkeypatch, tmp_path, process, payload=valid_payload("run-1")
    )

    assert state["output_status"] == "partial"
    assert state["status"] == "passed"
    assert state["execution_status"] == "completed"
    assert state["result_status"] == "valid"
    assert state["results"]["summary"]["passed"] == 1


def test_execute_terminates_still_running_process_after_stdout_failure(
    monkeypatch, tmp_path
):
    process = FakeProcess(returncode=1, running=True)
    process.stdout = RaisingStdout(["line one\n"], OSError("pipe broken"))

    state = execute_with_process(monkeypatch, tmp_path, process)

    assert process.terminated is True
    assert process.killed is False
    assert state["output_status"] == "partial"
    assert state["execution_status"] == "completed"
    assert state["returncode"] == 1
    assert state["status"] == "failed"
    assert "测试进程仍在运行" in state["output"]


def test_execute_does_not_pass_when_wait_raises(monkeypatch, tmp_path):
    process = FakeProcess(
        ["line one\n"], returncode=0, wait_sequence=[OSError("no child process")]
    )

    state = execute_with_process(
        monkeypatch, tmp_path, process, payload=valid_payload("run-1")
    )

    assert state["returncode"] is None
    assert state["execution_status"] == "reap_failed"
    assert state["status"] == "failed"
    assert state["output_status"] == "complete"
    assert "等待测试进程结束时发生异常" in state["output"]
    assert "无法确认进程真实退出码" in state["output"]


def test_execute_never_leaves_status_running_when_reclaim_raises(monkeypatch, tmp_path):
    process = FakeProcess(returncode=0, running=True, poll_error=OSError("poll failed"))
    process.stdout = RaisingStdout([], OSError("read failed"))

    state = execute_with_process(monkeypatch, tmp_path, process)

    assert state["status"] == "failed"
    assert state["status"] != "running"


def test_execute_marks_output_failed_on_start_failure(monkeypatch, tmp_path):
    def fail_to_start(*args, **kwargs):
        raise OSError("pytest unavailable")

    monkeypatch.setattr(web.subprocess, "Popen", fail_to_start)
    monkeypatch.setattr(web, "RESULTS_PATH", tmp_path / "results.json")

    manager = make_running_manager("run-1")
    manager._execute(["python", "-m", "pytest"], "run-1")

    state = manager.snapshot()
    assert state["status"] == "failed"
    assert state["execution_status"] == "start_failed"
    assert state["output_status"] == "failed"
    assert state["returncode"] == -1


def test_execute_kills_after_terminate_timeout(monkeypatch, tmp_path):
    process = FakeProcess(
        returncode=1,
        running=True,
        wait_sequence=[web.subprocess.TimeoutExpired("pytest", 10), 1],
    )
    process.stdout = RaisingStdout([], OSError("read failed"))

    state = execute_with_process(monkeypatch, tmp_path, process)

    assert process.terminated is True
    assert process.killed is True
    assert state["returncode"] == 1
    assert state["execution_status"] == "completed"
    assert state["status"] == "failed"
    assert "未在限时内结束" in state["output"]


def test_execute_reaps_failed_when_kill_times_out(monkeypatch, tmp_path):
    process = FakeProcess(
        returncode=1,
        running=True,
        wait_sequence=[
            web.subprocess.TimeoutExpired("pytest", 10),
            web.subprocess.TimeoutExpired("pytest", 10),
        ],
    )
    process.stdout = RaisingStdout([], OSError("read failed"))

    state = execute_with_process(monkeypatch, tmp_path, process)

    assert process.killed is True
    assert state["returncode"] is None
    assert state["execution_status"] == "reap_failed"
    assert state["status"] == "failed"
    assert "仍无法回收" in state["output"]


def test_execute_reaps_failed_when_kill_raises(monkeypatch, tmp_path):
    process = FakeProcess(
        returncode=1,
        running=True,
        kill_error=OSError("no such process"),
        wait_sequence=[web.subprocess.TimeoutExpired("pytest", 10)],
    )
    process.stdout = RaisingStdout([], OSError("read failed"))

    state = execute_with_process(monkeypatch, tmp_path, process)

    assert process.killed is True
    assert state["returncode"] is None
    assert state["execution_status"] == "reap_failed"
    assert state["status"] == "failed"
    assert "强制结束测试进程失败" in state["output"]


def test_execute_reaps_failed_when_poll_raises(monkeypatch, tmp_path):
    process = FakeProcess(returncode=0, poll_error=OSError("poll failed"))
    process.stdout = RaisingStdout([], OSError("read failed"))

    state = execute_with_process(monkeypatch, tmp_path, process)

    assert state["returncode"] is None
    assert state["execution_status"] == "reap_failed"
    assert state["status"] == "failed"
    assert "查询测试进程状态时发生异常" in state["output"]


def test_execute_marks_completed_when_wait_returns_real_exit_code(
    monkeypatch, tmp_path
):
    state = execute_with_process(
        monkeypatch, tmp_path, FakeProcess(["line one\n"], returncode=1)
    )

    assert state["execution_status"] == "completed"
    assert state["returncode"] == 1
    assert state["status"] == "failed"
    assert state["status"] != "running"


def test_execute_does_not_mark_completed_when_exit_code_unknown(monkeypatch, tmp_path):
    process = FakeProcess(
        ["line one\n"], returncode=0, wait_sequence=[OSError("no child process")]
    )

    state = execute_with_process(monkeypatch, tmp_path, process)

    assert state["execution_status"] == "reap_failed"
    assert state["returncode"] is None
    assert state["status"] == "failed"
    assert state["status"] != "running"


def test_execute_drained_process_exits_normally(monkeypatch, tmp_path):
    process = FakeProcess(["line one\n"], returncode=0)

    state = execute_with_process(
        monkeypatch, tmp_path, process, payload=valid_payload("run-1")
    )

    assert state["execution_status"] == "completed"
    assert state["returncode"] == 0
    assert state["status"] == "passed"
    assert process.terminated is False
    assert process.killed is False
    assert process.wait_calls == [web._REAP_TIMEOUT]


def test_execute_terminates_after_drained_grace_timeout(monkeypatch, tmp_path):
    process = FakeProcess(
        ["line one\n"],
        returncode=1,
        wait_sequence=[web.subprocess.TimeoutExpired("pytest", 10), 1],
    )

    state = execute_with_process(monkeypatch, tmp_path, process)

    assert process.terminated is True
    assert process.killed is False
    assert state["execution_status"] == "completed"
    assert state["returncode"] == 1
    assert state["status"] == "failed"
    assert len(process.wait_calls) == 2


def test_execute_kills_after_terminate_timeout_when_drained(monkeypatch, tmp_path):
    process = FakeProcess(
        ["line one\n"],
        returncode=1,
        wait_sequence=[
            web.subprocess.TimeoutExpired("pytest", 10),
            web.subprocess.TimeoutExpired("pytest", 10),
            1,
        ],
    )

    state = execute_with_process(monkeypatch, tmp_path, process)

    assert process.terminated is True
    assert process.killed is True
    assert state["execution_status"] == "completed"
    assert state["returncode"] == 1
    assert state["status"] == "failed"
    assert len(process.wait_calls) == 3


def test_execute_recovers_when_terminate_fails_but_process_exited(
    monkeypatch, tmp_path
):
    process = FakeProcess(
        ["line one\n"],
        returncode=0,
        terminate_error=OSError("no such process"),
        wait_sequence=[web.subprocess.TimeoutExpired("pytest", 10)],
    )

    state = execute_with_process(
        monkeypatch, tmp_path, process, payload=valid_payload("run-1")
    )

    assert process.terminated is True
    assert process.killed is False
    assert state["execution_status"] == "completed"
    assert state["returncode"] == 0
    assert state["status"] == "passed"
    assert "终止测试进程失败" in state["output"]
    assert len(process.wait_calls) == 1


def test_execute_kills_when_terminate_fails_and_still_running(monkeypatch, tmp_path):
    process = FakeProcess(
        ["line one\n"],
        returncode=1,
        running=True,
        terminate_error=OSError("no such process"),
        wait_sequence=[
            web.subprocess.TimeoutExpired("pytest", 10),
            1,
        ],
    )

    state = execute_with_process(monkeypatch, tmp_path, process)

    assert process.terminated is True
    assert process.killed is True
    assert state["execution_status"] == "completed"
    assert state["returncode"] == 1
    assert state["status"] == "failed"
    assert "终止测试进程失败" in state["output"]
    assert len(process.wait_calls) == 2


def test_execute_reaps_failed_when_terminate_and_kill_both_fail(monkeypatch, tmp_path):
    process = FakeProcess(
        ["line one\n"],
        returncode=1,
        running=True,
        terminate_error=OSError("no such process"),
        kill_error=OSError("no such process"),
        wait_sequence=[web.subprocess.TimeoutExpired("pytest", 10)],
    )

    state = execute_with_process(monkeypatch, tmp_path, process)

    assert process.killed is True
    assert state["returncode"] is None
    assert state["execution_status"] == "reap_failed"
    assert state["status"] == "failed"
    assert "终止测试进程失败" in state["output"]
    assert "强制结束测试进程失败" in state["output"]
    assert len(process.wait_calls) == 1


def test_execute_reaps_failed_when_kill_wait_times_out(monkeypatch, tmp_path):
    process = FakeProcess(
        ["line one\n"],
        returncode=1,
        wait_sequence=[
            web.subprocess.TimeoutExpired("pytest", 10),
            web.subprocess.TimeoutExpired("pytest", 10),
            web.subprocess.TimeoutExpired("pytest", 10),
        ],
    )

    state = execute_with_process(monkeypatch, tmp_path, process)

    assert process.killed is True
    assert state["returncode"] is None
    assert state["execution_status"] == "reap_failed"
    assert state["status"] == "failed"
    assert "仍无法回收" in state["output"]
    assert len(process.wait_calls) == 3


def test_execute_never_leaves_running_across_failure_paths(monkeypatch, tmp_path):
    timeout = web.subprocess.TimeoutExpired("pytest", 10)
    scenarios = [
        FakeProcess(
            ["line\n"], returncode=1, wait_sequence=[timeout, timeout, timeout]
        ),
        FakeProcess(
            ["line\n"],
            returncode=1,
            running=True,
            terminate_error=OSError("term"),
            kill_error=OSError("kill"),
            wait_sequence=[timeout],
        ),
        FakeProcess(["line\n"], returncode=0, wait_sequence=[OSError("wait")]),
    ]

    for process in scenarios:
        state = execute_with_process(monkeypatch, tmp_path, process)
        assert state["status"] == "failed"
        assert state["status"] != "running"
        assert state["execution_status"] != "start_failed"


def test_execute_never_marks_completed_without_confirmed_exit_code(
    monkeypatch, tmp_path
):
    timeout = web.subprocess.TimeoutExpired("pytest", 10)
    scenarios = [
        FakeProcess(
            ["line\n"], returncode=1, wait_sequence=[timeout, timeout, timeout]
        ),
        FakeProcess(
            ["line\n"],
            returncode=1,
            running=True,
            terminate_error=OSError("term"),
            kill_error=OSError("kill"),
            wait_sequence=[timeout],
        ),
        FakeProcess(["line\n"], returncode=0, wait_sequence=[OSError("wait")]),
    ]

    for process in scenarios:
        state = execute_with_process(monkeypatch, tmp_path, process)
        assert state["returncode"] is None
        assert state["execution_status"] == "reap_failed"
        assert state["execution_status"] != "completed"


def test_status_snapshot_exposes_frontend_fields():
    state = RunManager().snapshot()

    for field in (
        "status",
        "execution_status",
        "result_status",
        "output_status",
        "returncode",
        "run_id",
        "suite",
        "output",
        "results",
        "elapsed",
    ):
        assert field in state


def test_frontend_declares_status_handling():
    app_js = (web.STATIC_DIR / "app.js").read_text(encoding="utf-8")

    for fragment in (
        "start_failed",
        "reap_failed",
        "退出码未知",
        "日志采集不完整",
        "execution_status",
        "result_status",
        "output_status",
        "returncode",
    ):
        assert fragment in app_js, fragment
