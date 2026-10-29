"""Web console command construction, server, and run-manager tests."""

import http.client
import json
import threading
import time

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
    def __init__(self, lines=(), returncode=0):
        self.stdout = list(lines)
        self.returncode = returncode

    def wait(self):
        return self.returncode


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


def test_execute_reads_matching_results_and_marks_passed(monkeypatch, tmp_path):
    process = FakeProcess(["line one\n", "line two\n"], returncode=0)
    captured = {}

    def fake_popen(*args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return process

    results_path = tmp_path / "results.json"
    results_path.write_text(
        json.dumps(
            {
                "run_id": "run-1",
                "summary": {"total": 1, "passed": 1},
                "tests": [
                    {
                        "nodeid": "tests/test_demo.py::test_demo",
                        "name": "test_demo",
                        "outcome": "passed",
                        "duration": 0.01,
                        "message": "",
                    }
                ],
            }
        ),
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
    assert state["results"]["tests"][0]["name"] == "test_demo"
    assert "line one" in state["output"]
    assert "$ python pytest --verbose" in state["output"]
    assert captured["kwargs"]["cwd"] == web.PROJECT_ROOT
    assert captured["kwargs"]["env"]["LATC_RUN_ID"] == "run-1"
    assert captured["kwargs"]["encoding"] == "utf-8"


def test_execute_ignores_results_from_previous_run(monkeypatch, tmp_path):
    results_path = tmp_path / "results.json"
    results_path.write_text(
        json.dumps({"run_id": "other-run", "summary": {}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        web.subprocess, "Popen", lambda *args, **kwargs: FakeProcess(returncode=0)
    )
    monkeypatch.setattr(web, "RESULTS_PATH", results_path)

    manager = make_running_manager("run-1")
    manager._execute(["python", "-m", "pytest"], "run-1")

    state = manager.snapshot()
    assert state["status"] == "passed"
    assert state["returncode"] == 0
    assert state["results"] is None


def test_execute_rejects_non_object_results(monkeypatch, tmp_path):
    results_path = tmp_path / "results.json"
    results_path.write_text(json.dumps([{"run_id": "run-1"}]), encoding="utf-8")
    monkeypatch.setattr(
        web.subprocess, "Popen", lambda *args, **kwargs: FakeProcess(returncode=0)
    )
    monkeypatch.setattr(web, "RESULTS_PATH", results_path)

    manager = make_running_manager("run-1")
    manager._execute(["python", "-m", "pytest"], "run-1")

    state = manager.snapshot()
    assert state["status"] == "passed"
    assert state["results"] is None
    assert "结构化结果格式无效" in state["output"]


@pytest.mark.parametrize(
    "payload",
    [
        {"run_id": "run-1", "summary": {}},
        {"run_id": "run-1", "tests": [], "summary": []},
        {"run_id": "run-1", "tests": ["not-a-dict"], "summary": {}},
        {
            "run_id": "run-1",
            "tests": [{"name": "test_demo", "duration": "1.0"}],
            "summary": {},
        },
        {
            "run_id": "run-1",
            "tests": [{"name": "test_demo", "duration": True}],
            "summary": {},
        },
    ],
)
def test_execute_rejects_results_the_ui_cannot_render(monkeypatch, tmp_path, payload):
    results_path = tmp_path / "results.json"
    results_path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(
        web.subprocess, "Popen", lambda *args, **kwargs: FakeProcess(returncode=0)
    )
    monkeypatch.setattr(web, "RESULTS_PATH", results_path)

    manager = make_running_manager("run-1")
    manager._execute(["python", "-m", "pytest"], "run-1")

    state = manager.snapshot()
    assert state["status"] == "passed"
    assert state["results"] is None
    assert "结构化结果格式无效" in state["output"]


def test_execute_handles_corrupt_results(monkeypatch, tmp_path):
    results_path = tmp_path / "results.json"
    results_path.write_text("{", encoding="utf-8")
    monkeypatch.setattr(
        web.subprocess, "Popen", lambda *args, **kwargs: FakeProcess(returncode=0)
    )
    monkeypatch.setattr(web, "RESULTS_PATH", results_path)

    manager = make_running_manager("run-1")
    manager._execute(["python", "-m", "pytest"], "run-1")

    state = manager.snapshot()
    assert state["status"] == "passed"
    assert state["results"] is None
    assert "读取结构化结果失败" in state["output"]


def test_execute_reports_missing_results_file(monkeypatch, tmp_path):
    monkeypatch.setattr(
        web.subprocess, "Popen", lambda *args, **kwargs: FakeProcess(returncode=0)
    )
    monkeypatch.setattr(web, "RESULTS_PATH", tmp_path / "missing.json")

    manager = make_running_manager("run-1")
    manager._execute(["python", "-m", "pytest"], "run-1")

    state = manager.snapshot()
    assert state["status"] == "passed"
    assert state["results"] is None
    assert "未生成结构化结果文件" in state["output"]


def test_execute_marks_nonzero_exit_as_failed(monkeypatch, tmp_path):
    results_path = tmp_path / "results.json"
    results_path.write_text(
        json.dumps(
            {
                "run_id": "run-1",
                "summary": {"total": 1, "failed": 1},
                "tests": [
                    {
                        "nodeid": "tests/test_demo.py::test_demo",
                        "name": "test_demo",
                        "outcome": "failed",
                        "duration": 0.01,
                        "message": "boom",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        web.subprocess,
        "Popen",
        lambda *args, **kwargs: FakeProcess(returncode=1),
    )
    monkeypatch.setattr(web, "RESULTS_PATH", results_path)

    manager = make_running_manager("run-1")
    manager._execute(["python", "-m", "pytest"], "run-1")

    state = manager.snapshot()
    assert state["status"] == "failed"
    assert state["returncode"] == 1
    assert state["results"]["summary"]["failed"] == 1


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
