"""Real-DOM verification of console status rendering via headless Chrome/Edge.

The harness patches a copy of ``web/index.html`` so it loads the real
``app.js``/``styles.css`` with ``fetch`` stubbed out, then drives
``renderRun``/``completionMessage``/``showToast`` and serialises its
assertions into the DOM. No browser automation dependency is required; an
installed Chrome or Edge is used directly through ``--headless --dump-dom``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from app.config import PROJECT_ROOT

pytestmark = pytest.mark.unit

WEB_DIR = PROJECT_ROOT / "web"
HARNESS_JS = Path(__file__).with_name("frontend") / "dom_check.js"
RESULT_PATTERN = re.compile(r'<pre id="dom-test-result">(.*?)</pre>', re.DOTALL)

_BROWSER_CANDIDATES = (
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
)


def find_browser() -> Path | None:
    configured = os.environ.get("CHROME_BIN")
    if configured:
        candidate = Path(configured)
        if candidate.is_file():
            return candidate
    for candidate in _BROWSER_CANDIDATES:
        if candidate.is_file():
            return candidate
    for name in ("chrome", "msedge", "google-chrome", "chromium"):
        located = shutil.which(name)
        if located:
            return Path(located)
    return None


BROWSER = find_browser()
REQUIRE_BROWSER = os.environ.get("LATC_REQUIRE_BROWSER") == "1"


def build_harness(directory: Path) -> Path:
    shutil.copyfile(WEB_DIR / "app.js", directory / "app.js")
    shutil.copyfile(WEB_DIR / "styles.css", directory / "styles.css")
    shutil.copyfile(HARNESS_JS, directory / "dom_check.js")

    index = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    stub = (
        "<script>window.fetch = function () { "
        "return new Promise(function () {}); };</script>"
    )
    patched = index.replace(
        '<link rel="stylesheet" href="/styles.css">',
        '<link rel="stylesheet" href="styles.css">',
    ).replace(
        '<script src="/app.js" defer></script>',
        stub
        + '\n  <script src="app.js" defer></script>'
        + '\n  <script src="dom_check.js" defer></script>',
    )
    assert "dom_check.js" in patched
    page = directory / "harness.html"
    page.write_text(patched, encoding="utf-8")
    return page


def run_harness(
    browser: Path, page: Path, profile: Path
) -> subprocess.CompletedProcess:
    command = [
        str(browser),
        "--headless=new",
        "--disable-gpu",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--allow-file-access-from-files",
        f"--user-data-dir={profile}",
        "--virtual-time-budget=3000",
        "--dump-dom",
        page.as_uri(),
    ]
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )


@pytest.mark.skipif(
    BROWSER is None and not REQUIRE_BROWSER,
    reason="需要本机 Chrome 或 Edge 做真实 DOM 验证",
)
def test_console_dom_status_and_toast_rendering(tmp_path):
    if BROWSER is None:
        pytest.fail("LATC_REQUIRE_BROWSER=1，但未找到 Chrome/Chromium")
    page = build_harness(tmp_path)
    completed = run_harness(BROWSER, page, tmp_path / "profile")

    assert completed.returncode == 0, completed.stderr[-2000:]
    match = RESULT_PATTERN.search(completed.stdout)
    assert match, completed.stdout[-2000:] + completed.stderr[-1000:]

    payload = json.loads(match.group(1))
    failures = [item for item in payload["results"] if not item["pass"]]
    assert not failures, "\n".join(
        f"{item['name']}: {item['detail']}" for item in failures
    )
    assert payload["total"] >= 30
    assert payload["failures"] == 0
