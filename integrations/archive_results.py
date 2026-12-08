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
import os
import re
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

from app.config import PROJECT_ROOT
from app.results import results_validation_error

DEFAULT_HISTORY_DIR = PROJECT_ROOT / "reports" / "history"
_UNSAFE_FILENAME = re.compile(r"[^A-Za-z0-9_-]+")


class ArchiveError(ValueError):
    """The input is invalid or cannot be archived safely."""


def _safe_part(value: str) -> str:
    cleaned = _UNSAFE_FILENAME.sub("_", value).strip("._")
    return cleaned or "unknown"


def _publish_without_overwrite(temporary: Path, path: Path) -> None:
    """Atomically publish complete contents; FileExistsError means retry."""

    if os.name == "nt":
        # Unlike POSIX, Windows rename refuses to replace an existing target.
        temporary.rename(path)
    else:
        os.link(temporary, path)


def archive_payload(payload: object, history_dir: Path) -> Path:
    """Validate and atomically copy one result payload into the history dir."""

    reason = results_validation_error(payload)
    if reason is not None:
        raise ArchiveError(f"核心结果无效：{reason}")
    assert isinstance(payload, dict)

    run_id = _safe_part(payload["run_id"])
    finished_at = _safe_part(payload["finished_at"])
    stem = f"{finished_at}_{run_id}"
    temporary = None
    try:
        history_dir.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", delete=False, dir=history_dir,
            prefix=".archive-", suffix=".tmp",
        ) as file:
            temporary = Path(file.name)
            json.dump(payload, file, ensure_ascii=False, indent=2)
            file.write("\n")

        counter = 0
        while True:
            basename = f"{stem}-{counter}" if counter else stem
            path = history_dir / f"{basename}.json"
            try:
                _publish_without_overwrite(temporary, path)
                return path
            except FileExistsError:
                counter += 1
    except OSError as exc:
        raise ArchiveError(f"无法安全写入归档 {history_dir}：{exc}") from exc
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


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
