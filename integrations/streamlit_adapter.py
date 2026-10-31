"""Adapt core structured results to streamlit-test-ui component inputs.

The UI components consume two shapes:

* per-case rows with ``status`` and ``duration_ms`` (status badges/charts);
* history rows with ``run_id``/``date``/``total``/``passed``/``failed``/``p95_ms``.

Core results are pytest-centric (``outcome``, seconds). This module translates
them without importing Streamlit or the UI project. It deliberately omits
``domain``/``severity``: core results do not carry those fields, and inventing
them would make the UI lie.

Usage::

    python -m integrations.streamlit_adapter reports/web-results.json \
        --history-dir reports/history \
        --output reports/streamlit-view.json
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from app.config import PROJECT_ROOT
from app.results import results_validation_error

SCHEMA_VERSION = "1.0"


class StreamlitAdapterError(ValueError):
    """The core result cannot be translated into a trustworthy UI payload."""


@dataclass(frozen=True)
class HistoryView:
    """Chronological history rows plus skipped-input notes."""

    rows: tuple[dict[str, Any], ...] = ()
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class StreamlitView:
    """One UI payload plus non-fatal notes for the operator."""

    payload: dict[str, Any]
    warnings: tuple[str, ...] = ()


def _validated(payload: object) -> dict[str, Any]:
    reason = results_validation_error(payload)
    if reason is not None:
        raise StreamlitAdapterError(f"核心结果无效：{reason}")
    assert isinstance(payload, dict)  # narrowed by results_validation_error
    return payload


def _category(nodeid: str) -> str:
    prefix = nodeid.split("::", 1)[0].strip()
    return prefix or "unknown"


def quantile(values: list[float], q: float) -> float:
    """Linear-interpolation quantile; matches the UI component implementation."""

    if not values:
        return 0.0
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    fraction = position - low
    return ordered[low] * (1 - fraction) + ordered[high] * fraction


def adapt_results(payload: object) -> list[dict[str, Any]]:
    """Translate core tests into rows accepted by status/chart components."""

    data = _validated(payload)
    return [
        {
            "case_id": test["nodeid"],
            "title": test["name"],
            "category": _category(test["nodeid"]),
            "status": test["outcome"],
            "duration_ms": round(float(test["duration"]) * 1000, 3),
        }
        for test in data["tests"]
    ]


def history_row(payload: object) -> dict[str, Any]:
    """Translate one run into a UI history row.

    ``failed`` includes core ``errors`` so the UI's failure metric reflects every
    non-passing, non-skipped case. ``errors`` is carried alongside for callers
    that want the breakdown; the bundled component ignores unknown keys.
    """

    data = _validated(payload)
    summary = data["summary"]
    durations = [
        round(float(test["duration"]) * 1000, 3)
        for test in data["tests"]
        if test["outcome"] != "skipped"
    ]
    return {
        "run_id": data["run_id"],
        "date": data["finished_at"],
        "total": summary["total"],
        "passed": summary["passed"],
        "failed": summary["failed"] + summary["errors"],
        "errors": summary["errors"],
        "p95_ms": round(quantile(durations, 0.95), 3),
    }


def build_history(payloads: Iterable[object]) -> HistoryView:
    """Build chronological, de-duplicated history rows from core payloads."""

    warnings: list[str] = []
    valid: list[dict[str, Any]] = []
    for index, payload in enumerate(payloads):
        reason = results_validation_error(payload)
        if reason is not None:
            warnings.append(f"历史结果第 {index + 1} 项无效，已跳过：{reason}")
            continue
        assert isinstance(payload, dict)  # narrowed by results_validation_error
        valid.append(payload)

    valid.sort(key=lambda item: (item["finished_at"], item["run_id"]))
    rows: dict[str, dict[str, Any]] = {}
    for payload in valid:
        row = history_row(payload)
        run_id = row["run_id"]
        if run_id in rows:
            warnings.append(
                f"历史中存在重复 run_id={run_id}，保留 finished_at 最新的一条"
            )
        rows[run_id] = row

    ordered = sorted(rows.values(), key=lambda row: (row["date"], row["run_id"]))
    return HistoryView(rows=tuple(ordered), warnings=tuple(warnings))


def _read_history(history_dir: str | Path) -> tuple[list[object], list[str]]:
    """Read raw payloads from an archive directory plus file-level warnings."""

    directory = Path(history_dir)
    if not directory.is_dir():
        return [], []

    warnings: list[str] = []
    payloads: list[object] = []
    for path in sorted(directory.glob("*.json")):
        try:
            payloads.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            warnings.append(f"无法读取历史文件 {path.name}：{exc}")
    return payloads, warnings


def load_history(history_dir: str | Path) -> HistoryView:
    """Read ``*.json`` core payloads from an archive directory.

    A missing directory means "no history yet" and is not a warning. Invalid
    files are skipped with a warning instead of breaking the whole view.
    """

    payloads, read_warnings = _read_history(history_dir)
    view = build_history(payloads)
    return HistoryView(rows=view.rows, warnings=tuple(read_warnings) + view.warnings)


def build_view(
    payload: object,
    *,
    history_payloads: Iterable[object] = (),
) -> StreamlitView:
    """Build one viewer payload, including the current run in the history."""

    data = _validated(payload)
    history = build_history([*history_payloads, data])
    view = {
        "schema_version": SCHEMA_VERSION,
        "run": {
            "run_id": data["run_id"],
            "finished_at": data["finished_at"],
            "exit_status": data["exit_status"],
            "summary": data["summary"],
        },
        "results": adapt_results(data),
        "history": list(history.rows),
    }
    return StreamlitView(payload=view, warnings=history.warnings)


def _write_json(path: Path, payload: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temporary.replace(path)
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="integrations.streamlit_adapter",
        description="把核心测试结果转换为 streamlit-test-ui 组件输入 JSON",
    )
    parser.add_argument("input", type=Path, help="核心结果 JSON")
    parser.add_argument(
        "--history-dir",
        type=Path,
        default=PROJECT_ROOT / "reports" / "history",
        help="归档历史目录（默认 reports/history；不存在时视为暂无历史）",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "reports" / "streamlit-view.json",
        help="输出路径（默认 reports/streamlit-view.json）",
    )
    args = parser.parse_args(argv)

    try:
        raw = json.loads(args.input.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(f"[错误] 无法读取 {args.input}：{exc}", file=sys.stderr)
        return 2

    payloads, read_warnings = _read_history(args.history_dir)
    try:
        view = build_view(raw, history_payloads=payloads)
    except StreamlitAdapterError as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 2

    for warning in (*read_warnings, *view.warnings):
        print(f"[提示] {warning}")
    print(_write_json(args.output, view.payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
