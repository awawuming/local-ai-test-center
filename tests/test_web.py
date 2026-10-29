"""Web console command construction, server, and run-manager tests."""

import http.client
import json
import threading
import time

import pytest

import app.web as web
from app.config import PROJECT_ROOT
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
    assert "--results-md=reports/web-results.md" in command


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
    selected = [command[index + 1] for index, value in enumerate(command) if value == "--case-id"]
    assert selected == ["addition", "json_format"]


@pytest.mark.parametrize("suite", ["errors", "response"])
def test_marker_suite_uses_matching_marker(suite):
    command = build_pytest_command({"suite": suite})
    assert command[-2:] == ["-m", suite]
    assert "--run-api" not in command


@pytest.mark.parametrize(
    "options",
    [
        {"suite": "unknown"},
        {"suite": "api", "model": "", "timeout_seconds": 90, "case_ids": ["addition"]},
        {"suite": "api", "model": "m", "timeout_seconds": 0, "case_ids": ["addition"]},
        {"suite": "api", "model": "m", "timeout_seconds": True, "case_ids": ["addition"]},
        {"suite": "api", "model": "m", "timeout_seconds": 90, "case_ids": []},
        {"suite": "api", "model": "m", "timeout_seconds": 90, "case_ids": ["unknown"]},
        {"suite": "api", "model": "m", "timeout_seconds": 90, "case_ids": ["addition", "addition"]},
    ],
)
def test_invalid_web_selection_is_rejected(options):
    with pytest.raises(ValueError):
        build_pytest_command(options)


def test_web_assets_and_launcher_exist():
    for relative_path in [
        "app/static/index.html",
        "app/static/styles.css",
        "app/static/app.js",
        "app/static/favicon.svg",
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
        self.cancel_calls = 0

    def snapshot(self):
        return dict(self.state)

    def start(self, command, suite):
        if self.error is not None:
            raise self.error
        self.calls.append((command, suite))
        return {"run_id": "stub-run", "suite": suite, "status": "running"}

    def cancel(self):
        if self.error is not None:
            raise self.error
        self.cancel_calls += 1
        state = dict(self.state)
        state["status"] = "cancelling"
        return state


class FakeProcess:
    def __init__(self, lines=(), returncode=0):
        self.stdout = list(lines)
        self.returncode = returncode
        self.terminated = False

    def wait(self):
        return self.returncode

    def terminate(self):
        self.terminated = True


def http_request(server, method, path, body=None, content_type=None):
    connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
    headers = {}
    if content_type is not None:
        headers["Content-Type"] = content_type
    if body is not None and not isinstance(body, bytes):
        body = json.dumps(body).encode("utf-8")
    try:
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        return response.status, response.getheader("Content-Type"), response.read()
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

    status, content_type, body = http_request(console_server, "GET", "/api/status")

    assert status == 200
    assert content_type == "application/json; charset=utf-8"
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
    status, content_type, body = http_request(console_server, "GET", "/")
    assert status == 200
    assert content_type == "text/html; charset=utf-8"
    assert body == (web.STATIC_DIR / "index.html").read_bytes()

    status, _, body = http_request(console_server, "GET", "/../app/web.py")
    assert status == 404
    assert json.loads(body)["error"]


def test_missing_report_returns_404(console_server, monkeypatch, tmp_path):
    monkeypatch.setattr(web, "REPORT_PATH", tmp_path / "missing-report.html")

    status, _, body = http_request(console_server, "GET", "/report")

    assert status == 404
    assert "报告尚未生成" in json.loads(body)["error"]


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

    status, _, payload = http_request(console_server, "POST", "/api/run", body, content_type)

    assert status == 400
    assert json.loads(payload)["error"]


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


def test_unknown_post_path_returns_404(console_server):
    status, _, body = http_request(
        console_server,
        "POST",
        "/api/unknown",
        {},
        "application/json",
    )

    assert status == 404
    assert json.loads(body)["error"] == "接口不存在"


def test_cancel_endpoint_requests_cancellation(console_server):
    manager = StubManager()
    console_server.manager = manager

    status, _, body = http_request(console_server, "POST", "/api/cancel")

    assert status == 202
    assert json.loads(body)["status"] == "cancelling"
    assert manager.cancel_calls == 1


def test_cancel_endpoint_returns_conflict_for_idle_run(console_server):
    console_server.manager = StubManager(error=RuntimeError("当前没有正在运行的测试"))

    status, _, body = http_request(console_server, "POST", "/api/cancel")

    assert status == 409
    assert "当前没有正在运行的测试" in json.loads(body)["error"]


def test_cancel_endpoint_reports_process_termination_failure(console_server):
    console_server.manager = StubManager(error=OSError("取消测试失败：拒绝访问"))

    status, _, body = http_request(console_server, "POST", "/api/cancel")

    assert status == 500
    assert "取消测试失败" in json.loads(body)["error"]


def test_web_ui_exposes_cancel_control():
    html = (web.STATIC_DIR / "index.html").read_text(encoding="utf-8")
    script = (web.STATIC_DIR / "app.js").read_text(encoding="utf-8")

    assert 'id="cancel-button"' in html
    assert '"/api/cancel"' in script
    assert "cancelled" in script


def test_start_rejects_second_run_and_sets_run_state(monkeypatch):
    manager = RunManager()
    manager._state["status"] = "running"
    with pytest.raises(RuntimeError):
        manager.start(["python", "-m", "pytest"], "offline")

    started = {}

    class FakeThread:
        def __init__(self, target, args, name, daemon):
            started["target"] = target
            started["args"] = args
            started["name"] = name
            started["daemon"] = daemon

        def start(self):
            started["started"] = True

    monkeypatch.setattr(web.threading, "Thread", FakeThread)
    fresh = RunManager()
    state = fresh.start(["python", "-m", "pytest"], "offline")

    assert state["status"] == "running"
    assert state["suite"] == "offline"
    assert len(state["run_id"]) == 32
    assert started["started"] is True
    assert started["args"][1] == state["run_id"]


def test_snapshot_reports_elapsed_while_running():
    manager = make_running_manager()
    manager._started_monotonic = time.monotonic() - 2.5

    assert manager.snapshot()["elapsed"] >= 2.0


def test_output_is_truncated_to_latest_characters():
    manager = RunManager()
    manager._append_output("x" * 300_000)

    assert len(manager.snapshot()["output"]) == 250_000


def test_execute_reads_matching_results_and_marks_passed(monkeypatch, tmp_path):
    process = FakeProcess(["line one\n", "line two\n"], returncode=0)
    captured = {}

    def fake_popen(*args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return process

    results_path = tmp_path / "results.json"
    results_path.write_text(
        json.dumps({"run_id": "run-1", "summary": {"passed": 1}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(web.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(web, "RESULTS_PATH", results_path)

    manager = make_running_manager("run-1")
    manager._execute(["python", "-m", "pytest", "--verbose"], "run-1")

    state = manager.snapshot()
    assert state["status"] == "passed"
    assert state["returncode"] == 0
    assert state["results"]["summary"]["passed"] == 1
    assert "line one" in state["output"]
    assert "$ python pytest --verbose" in state["output"]
    assert captured["kwargs"]["cwd"] == web.RUNTIME_ROOT
    assert captured["kwargs"]["env"]["LATC_RUN_ID"] == "run-1"
    assert captured["kwargs"]["encoding"] == "utf-8"


def test_execute_ignores_results_from_another_run(monkeypatch, tmp_path):
    results_path = tmp_path / "results.json"
    results_path.write_text(
        json.dumps({"run_id": "other-run", "summary": {}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(web.subprocess, "Popen", lambda *args, **kwargs: FakeProcess(returncode=1))
    monkeypatch.setattr(web, "RESULTS_PATH", results_path)

    manager = make_running_manager("run-1")
    manager._execute(["python", "-m", "pytest"], "run-1")

    state = manager.snapshot()
    assert state["status"] == "failed"
    assert state["returncode"] == 1
    assert state["results"] is None


def test_execute_reports_missing_results_file(monkeypatch, tmp_path):
    monkeypatch.setattr(web.subprocess, "Popen", lambda *args, **kwargs: FakeProcess(returncode=0))
    monkeypatch.setattr(web, "RESULTS_PATH", tmp_path / "missing.json")

    manager = make_running_manager("run-1")
    manager._execute(["python", "-m", "pytest"], "run-1")

    state = manager.snapshot()
    assert state["status"] == "passed"
    assert state["results"] is None
    assert "未生成结构化结果文件" in state["output"]


def test_execute_handles_process_start_failure(monkeypatch):
    def fail_to_start(*args, **kwargs):
        raise OSError("pytest unavailable")

    monkeypatch.setattr(web.subprocess, "Popen", fail_to_start)

    manager = make_running_manager("run-1")
    manager._execute(["python", "-m", "pytest"], "run-1")

    state = manager.snapshot()
    assert state["status"] == "failed"
    assert state["returncode"] == -1
    assert "无法启动 pytest：pytest unavailable" in state["output"]


def test_cancel_rejects_idle_run():
    with pytest.raises(RuntimeError):
        RunManager().cancel()


def test_cancel_terminates_active_process():
    manager = make_running_manager()
    process = FakeProcess()
    manager._process = process

    state = manager.cancel()

    assert state["status"] == "cancelling"
    assert process.terminated is True
    assert "正在取消测试" in state["output"]
    assert manager.cancel()["status"] == "cancelling"


def test_cancel_terminate_failure_restores_running_state():
    class FailingProcess(FakeProcess):
        def terminate(self):
            raise OSError("access denied")

    manager = make_running_manager()
    manager._process = FailingProcess()

    with pytest.raises(OSError, match="取消测试失败"):
        manager.cancel()

    state = manager.snapshot()
    assert state["status"] == "running"
    assert "取消测试失败：access denied" in state["output"]


def test_execute_marks_cancelled_without_starting_process(monkeypatch):
    monkeypatch.setattr(
        web.subprocess,
        "Popen",
        lambda *args, **kwargs: pytest.fail("must not start a cancelled run"),
    )
    manager = make_running_manager("run-1")
    manager._cancel_requested = True

    manager._execute(["python", "-m", "pytest"], "run-1")

    state = manager.snapshot()
    assert state["status"] == "cancelled"
    assert state["returncode"] == -1
    assert state["results"] is None


def test_execute_marks_cancelled_after_terminating_process(monkeypatch, tmp_path):
    process = FakeProcess(["starting\n"], returncode=1)
    manager = make_running_manager("run-1")

    def fake_popen(*args, **kwargs):
        manager._cancel_requested = True
        return process

    results_path = tmp_path / "results.json"
    results_path.write_text(
        json.dumps({"run_id": "run-1", "summary": {"passed": 1}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(web.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(web, "RESULTS_PATH", results_path)

    manager._execute(["python", "-m", "pytest"], "run-1")

    state = manager.snapshot()
    assert state["status"] == "cancelled"
    assert state["results"] is None
    assert process.terminated is True
