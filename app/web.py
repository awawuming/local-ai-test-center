"""Local-only web console for selecting and running the pytest suite."""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .cases import load_test_cases
from .client import OllamaClient
from .config import PROJECT_ROOT, load_config
from .errors import ConfigError, OllamaError

STATIC_DIR = PROJECT_ROOT / "web"
REPORT_PATH = PROJECT_ROOT / "reports" / "web-report.html"
RESULTS_PATH = PROJECT_ROOT / "reports" / "web-results.json"
SUITES = {"all", "offline", "api", "errors", "response"}
REAL_API_SUITES = {"all", "api"}
LOCAL_HOSTS = {"127.0.0.1", "localhost"}
REPORT_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "img-src data:; font-src data:; connect-src 'none'; form-action 'none'; "
    "base-uri 'none'"
)
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
}


def _results_are_renderable(payload: object) -> bool:
    """Reject result shapes the web UI cannot render without raising."""

    if not isinstance(payload, dict):
        return False
    if not isinstance(payload.get("summary"), dict):
        return False
    tests = payload.get("tests")
    if not isinstance(tests, list):
        return False
    for test in tests:
        if not isinstance(test, dict):
            return False
        duration = test.get("duration")
        if isinstance(duration, bool) or not isinstance(duration, (int, float)):
            return False
    return True


def build_pytest_command(options: dict) -> list[str]:
    """Validate web selections and build an argument list without a shell."""

    if not isinstance(options, dict):
        raise ValueError("请求体必须是 JSON 对象")
    suite = options.get("suite", "offline")
    if not isinstance(suite, str) or suite not in SUITES:
        raise ValueError(f"未知测试范围：{suite}")

    command = [
        sys.executable,
        "-m",
        "pytest",
        "--html=reports/web-report.html",
        "--self-contained-html",
        "-p",
        "app.result_plugin",
        "--results-json=reports/web-results.json",
    ]
    if suite in REAL_API_SUITES:
        model = options.get("model")
        if not isinstance(model, str) or not model.strip() or len(model) > 200:
            raise ValueError("请选择有效的模型名称")
        timeout = options.get("timeout_seconds")
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout)
            or not 1 <= timeout <= 1800
        ):
            raise ValueError("超时时间必须是 1 到 1800 秒之间的数字")

        settings = load_config()
        valid_ids = {case.case_id for case in load_test_cases(settings.test_cases_path)}
        case_ids = options.get("case_ids")
        if (
            not isinstance(case_ids, list)
            or not case_ids
            or any(not isinstance(case_id, str) for case_id in case_ids)
        ):
            raise ValueError("真实 API 测试至少需要选择一组提示词")
        if len(case_ids) != len(set(case_ids)):
            raise ValueError("提示词选择不能重复")
        unknown_ids = set(case_ids) - valid_ids
        if unknown_ids:
            raise ValueError(f"未知提示词：{', '.join(sorted(unknown_ids))}")

        command.extend(
            [
                "--run-api",
                "--model",
                model.strip(),
                "--api-timeout",
                str(timeout),
            ]
        )
        for case_id in case_ids:
            command.extend(["--case-id", case_id])

    if suite == "api":
        command.extend(["-m", "api"])
    elif suite in {"errors", "response"}:
        command.extend(["-m", suite])
    return command


def get_bootstrap() -> dict:
    """Return UI options and a fast, non-fatal Ollama health check."""

    settings = load_config()
    cases = load_test_cases(settings.test_cases_path)
    health = {"online": False, "models": [], "error": ""}
    health_settings = replace(
        settings, timeout_seconds=min(settings.timeout_seconds, 3)
    )
    try:
        with OllamaClient(health_settings) as client:
            health["models"] = client.list_models()
        health["online"] = True
    except OllamaError as exc:
        health["error"] = str(exc)

    return {
        "config": {
            "base_url": settings.base_url,
            "model": settings.model,
            "timeout_seconds": settings.timeout_seconds,
        },
        "cases": [
            {
                "id": case.case_id,
                "prompt": case.prompt,
                "rules": [rule["type"] for rule in case.rules],
            }
            for case in cases
        ],
        "ollama": health,
    }


class RunManager:
    """Run at most one pytest subprocess and expose snapshots to handlers."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state = {
            "run_id": "",
            "suite": "",
            "status": "idle",
            "output": "",
            "results": None,
            "returncode": None,
            "elapsed": 0.0,
        }
        self._started_monotonic = 0.0

    def snapshot(self) -> dict:
        with self._lock:
            state = dict(self._state)
            if state["status"] == "running":
                state["elapsed"] = round(time.monotonic() - self._started_monotonic, 1)
            return state

    def _append_output(self, text: str) -> None:
        with self._lock:
            output = self._state["output"] + text
            self._state["output"] = output[-250_000:]

    def start(self, command: list[str], suite: str) -> dict:
        with self._lock:
            if self._state["status"] == "running":
                raise RuntimeError("已有测试正在运行，请等待完成")
            run_id = uuid.uuid4().hex
            self._state = {
                "run_id": run_id,
                "suite": suite,
                "status": "running",
                "output": "",
                "results": None,
                "returncode": None,
                "elapsed": 0.0,
            }
            self._started_monotonic = time.monotonic()

        thread = threading.Thread(
            target=self._execute,
            args=(command, run_id),
            name=f"pytest-{run_id[:8]}",
            daemon=True,
        )
        thread.start()
        return self.snapshot()

    def _execute(self, command: list[str], run_id: str) -> None:
        returncode = -1
        environment = os.environ.copy()
        environment["PYTHONUTF8"] = "1"
        environment["LATC_RUN_ID"] = run_id
        try:
            process = subprocess.Popen(
                command,
                cwd=PROJECT_ROOT,
                env=environment,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            self._append_output(f"$ python {' '.join(command[2:])}\n\n")
            for line in process.stdout:
                self._append_output(line)
            returncode = process.wait()
        except OSError as exc:
            self._append_output(f"\n无法启动 pytest：{exc}\n")

        results = None
        try:
            raw_results = RESULTS_PATH.read_text(encoding="utf-8")
        except FileNotFoundError:
            self._append_output("\n未生成结构化结果文件，请检查终端日志。\n")
        except (OSError, UnicodeDecodeError) as exc:
            self._append_output(f"\n读取结构化结果失败：{exc}\n")
        else:
            try:
                candidate = json.loads(raw_results)
            except json.JSONDecodeError as exc:
                self._append_output(f"\n读取结构化结果失败：{exc}\n")
            else:
                if not isinstance(candidate, dict):
                    self._append_output("\n结构化结果格式无效，已忽略。\n")
                elif candidate.get("run_id") != run_id:
                    self._append_output("\n结构化结果不属于本次运行，已忽略。\n")
                elif not _results_are_renderable(candidate):
                    self._append_output("\n结构化结果格式无效，已忽略。\n")
                else:
                    results = candidate

        with self._lock:
            self._state["results"] = results
            self._state["returncode"] = returncode
            self._state["status"] = "passed" if returncode == 0 else "failed"
            self._state["elapsed"] = round(
                time.monotonic() - self._started_monotonic, 1
            )


class ConsoleServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int]) -> None:
        super().__init__(address, ConsoleHandler)
        self.manager = RunManager()


class ConsoleHandler(BaseHTTPRequestHandler):
    """Serve a fixed asset allowlist and the local run API."""

    server: ConsoleServer

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, data: object, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8")

    def _send_error(self, status: int, message: str) -> None:
        self._send_json({"error": message}, status)

    def _request_is_local(self) -> bool:
        try:
            parsed = urlsplit(f"//{self.headers.get('Host', '')}")
            port = parsed.port
        except ValueError:
            return False
        if parsed.hostname not in LOCAL_HOSTS:
            return False
        return port in (None, self.server.server_address[1])

    def _origin_is_allowed(self) -> bool:
        origin = self.headers.get("Origin")
        if origin is None:
            return True
        try:
            parsed = urlsplit(origin)
        except ValueError:
            return False
        host = self.headers.get("Host", "")
        return parsed.scheme == "http" and parsed.netloc.lower() == host.lower()

    def _discard_body(self) -> None:
        """Consume an unread request body so Windows does not reset the connection."""
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return
        if 0 < length <= 16_384:
            self.rfile.read(length)

    def _read_json_body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("无效的 Content-Length") from exc
        if not 0 < length <= 16_384:
            raise ValueError("请求体为空或过大")
        body = self.rfile.read(length)
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Content-Type 必须是 application/json")
        try:
            return json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("请求体不是有效 JSON") from exc

    def do_GET(self) -> None:
        if not self._request_is_local():
            self._send_error(403, "仅允许本地访问")
            return
        path = urlsplit(self.path).path
        try:
            if path == "/api/bootstrap":
                data = get_bootstrap()
                data["run"] = self.server.manager.snapshot()
                self._send_json(data)
            elif path == "/api/status":
                self._send_json(self.server.manager.snapshot())
            elif path == "/report":
                body = REPORT_PATH.read_bytes()
                self._send_bytes(
                    200,
                    body,
                    "text/html; charset=utf-8",
                    {"Content-Security-Policy": REPORT_CSP},
                )
            elif path in STATIC_FILES:
                filename, content_type = STATIC_FILES[path]
                self._send_bytes(
                    200, (STATIC_DIR / filename).read_bytes(), content_type
                )
            else:
                self._send_error(404, "页面或接口不存在")
        except FileNotFoundError:
            self._send_error(404, "报告尚未生成，请先运行一次测试")
        except (ConfigError, OSError) as exc:
            self._send_error(500, str(exc))

    def do_POST(self) -> None:
        if not self._request_is_local():
            self._discard_body()
            self._send_error(403, "仅允许本地访问")
            return
        if not self._origin_is_allowed():
            self._discard_body()
            self._send_error(403, "跨站请求被拒绝")
            return
        if urlsplit(self.path).path != "/api/run":
            self._discard_body()
            self._send_error(404, "接口不存在")
            return
        try:
            options = self._read_json_body()
            command = build_pytest_command(options)
            state = self.server.manager.start(command, options.get("suite", "offline"))
            self._send_json(state, status=202)
        except ValueError as exc:
            self._send_error(400, str(exc))
        except RuntimeError as exc:
            self._send_error(409, str(exc))
        except ConfigError as exc:
            self._send_error(500, str(exc))

    def log_message(self, format_string: str, *args: object) -> None:
        print(f"[web] {self.address_string()} - {format_string % args}")


def main() -> int:
    parser = argparse.ArgumentParser(description="启动 Local AI Test Center 网页控制台")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("端口必须在 1 到 65535 之间")

    try:
        server = ConsoleServer(("127.0.0.1", args.port))
    except OSError as exc:
        print(f"启动失败，端口 {args.port} 可能被占用：{exc}")
        return 1

    url = f"http://127.0.0.1:{args.port}"
    print(f"Local AI Test Center 已启动：{url}")
    print("按 Ctrl+C 停止服务。关闭此窗口也会停止控制台。")
    if not args.no_browser:
        timer = threading.Timer(0.7, webbrowser.open, args=(url,))
        timer.daemon = True
        timer.start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n控制台已停止。")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
