"""Archive each core run so report history and dashboards have real inputs.

``reports/web-results.json`` is overwritten on every run. This tool copies a
validated run into ``reports/history/`` with a collision-safe name, without
touching the core runtime.

Usage::

    python -m integrations.archive_results reports/web-results.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from app.config import PROJECT_ROOT
from app.results import results_validation_error

DEFAULT_HISTORY_DIR = PROJECT_ROOT / "reports" / "history"
_UNSAFE_FILENAME = re.compile(r"[^A-Za-z0-9_-]+")


class ArchiveError(ValueError):
    """The source file is unreadable or is not a valid core result."""


def _safe_part(value: str) -> str:
    cleaned = _UNSAFE_FILENAME.sub("_", value).strip("._")
    return cleaned or "unknown"


def archive_payload(payload: object, history_dir: Path) -> Path:
    """Validate and atomically copy one result payload into the history dir."""

    reason = results_validation_error(payload)
    if reason is not None:
        raise ArchiveError(f"核心结果无效：{reason}")
    assert isinstance(payload, dict)

    run_id = _safe_part(payload["run_id"])
    finished_at = _safe_part(payload["finished_at"])
    history_dir.mkdir(parents=True, exist_ok=True)

    stem = f"{finished_at}_{run_id}"
    path = history_dir / f"{stem}.json"
    counter = 1
    while path.exists():
        path = history_dir / f"{stem}-{counter}.json"
        counter += 1

    temporary = history_dir / f"{path.name}.tmp"
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temporary.replace(path)
    return path


def archive_file(source: Path, history_dir: Path = DEFAULT_HISTORY_DIR) -> Path:
    try:
        payload = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ArchiveError(f"无法读取 {source}：{exc}") from exc
    return archive_payload(payload, history_dir)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="integrations.archive_results",
        description="归档核心结构化测试结果，供报告历史对比与看板使用",
    )
    parser.add_argument(
        "source", type=Path, help="核心结果 JSON（通常是 reports/web-results.json）"
    )
    parser.add_argument(
        "--history-dir",
        type=Path,
        default=DEFAULT_HISTORY_DIR,
        help=f"归档目录（默认 {DEFAULT_HISTORY_DIR}）",
    )
    args = parser.parse_args(argv)
    try:
        path = archive_file(args.source, args.history_dir)
    except ArchiveError as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 2
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
