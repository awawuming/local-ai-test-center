"""Streamlit adapter and component-contract tests."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from app.config import PROJECT_ROOT
from app.results import build_results_payload
from integrations.streamlit_adapter import (
    StreamlitAdapterError,
    adapt_results,
    build_history,
    build_view,
    history_row,
    load_history,
    main,
    quantile,
)

pytestmark = pytest.mark.unit

TESTS = [
    {
        "nodeid": "tests/test_api.py::test_pass",
        "name": "test_pass",
        "outcome": "passed",
        "duration": 0.1,
        "message": "",
    },
    {
        "nodeid": "tests/test_api.py::test_fail",
        "name": "test_fail",
        "outcome": "failed",
        "duration": 0.2,
        "message": "断言失败",
    },
    {
        "nodeid": "tests/test_api.py::test_error",
        "name": "test_error",
        "outcome": "error",
        "duration": 0.4,
        "message": "异常",
    },
    {
        "nodeid": "tests/test_response.py::test_skip",
        "name": "test_skip",
        "outcome": "skipped",
        "duration": 0.0,
        "message": "",
    },
]


def make_payload(
    run_id: str = "run-1",
    finished_at: str = "2026-10-30T10:00:00+00:00",
    tests: list[dict] | None = None,
) -> dict:
    cases = TESTS if tests is None else tests
    return build_results_payload(
        run_id=run_id,
        exit_status=1
        if any(case["outcome"] in ("failed", "error") for case in cases)
        else 0,
        tests=cases,
        finished_at=finished_at,
    )


def test_quantile_matches_linear_interpolation():
    assert quantile([], 0.95) == 0.0
    assert quantile([100.0], 0.95) == 100.0
    assert quantile([100.0, 200.0, 400.0], 0.95) == pytest.approx(380.0)


def test_adapt_results_maps_units_without_fake_fields():
    rows = adapt_results(make_payload())

    assert [row["status"] for row in rows] == ["passed", "failed", "error", "skipped"]
    assert [row["duration_ms"] for row in rows] == [100.0, 200.0, 400.0, 0.0]
    assert rows[0]["case_id"] == "tests/test_api.py::test_pass"
    assert rows[3]["category"] == "tests/test_response.py"
    assert all("domain" not in row and "severity" not in row for row in rows)


def test_history_row_combines_errors_and_computes_p95():
    row = history_row(make_payload())

    assert row["run_id"] == "run-1"
    assert row["date"] == "2026-10-30T10:00:00+00:00"
    assert row["total"] == 4
    assert row["passed"] == 1
    assert row["failed"] == 2
    assert row["errors"] == 1
    assert row["p95_ms"] == pytest.approx(380.0)


def test_build_history_sorts_and_deduplicates_run_ids():
    older = make_payload("run-1", "2026-10-29T10:00:00+00:00")
    newer = make_payload("run-1", "2026-10-30T10:00:00+00:00")
    other = make_payload("run-2", "2026-10-28T10:00:00+00:00")

    view = build_history([newer, older, other])

    assert [row["run_id"] for row in view.rows] == ["run-2", "run-1"]
    assert view.rows[-1]["date"] == "2026-10-30T10:00:00+00:00"
    assert any("重复 run_id=run-1" in warning for warning in view.warnings)


def test_build_history_skips_invalid_payloads():
    view = build_history([{"run_id": "broken"}, make_payload()])

    assert len(view.rows) == 1
    assert any("历史结果第 1 项无效" in warning for warning in view.warnings)


def test_build_view_includes_current_run_in_history():
    history = [make_payload("run-0", "2026-10-28T10:00:00+00:00")]
    view = build_view(make_payload(), history_payloads=history).payload

    assert view["schema_version"] == "1.0"
    assert view["run"]["run_id"] == "run-1"
    assert [row["run_id"] for row in view["history"]] == ["run-0", "run-1"]
    assert len(view["results"]) == 4


def test_build_view_rejects_invalid_payload():
    with pytest.raises(StreamlitAdapterError, match="核心结果无效"):
        build_view({"run_id": "x"})


def test_load_history_handles_missing_directory(tmp_path):
    view = load_history(tmp_path / "missing")
    assert view.rows == ()
    assert view.warnings == ()


def test_load_history_reports_bad_files_and_shapes(tmp_path):
    (tmp_path / "bad.json").write_text("{not json", encoding="utf-8")
    (tmp_path / "wrong.json").write_text(json.dumps({"run_id": "x"}), encoding="utf-8")
    (tmp_path / "good.json").write_text(json.dumps(make_payload()), encoding="utf-8")

    view = load_history(tmp_path)

    assert len(view.rows) == 1
    assert any("bad.json" in warning for warning in view.warnings)
    assert any("历史结果第" in warning for warning in view.warnings)


def test_cli_writes_view_with_history(tmp_path):
    input_path = tmp_path / "results.json"
    input_path.write_text(json.dumps(make_payload()), encoding="utf-8")
    history_dir = tmp_path / "history"
    history_dir.mkdir()
    (history_dir / "older.json").write_text(
        json.dumps(make_payload("run-0", "2026-10-28T10:00:00+00:00")),
        encoding="utf-8",
    )
    output = tmp_path / "out" / "view.json"

    assert (
        main(
            [
                str(input_path),
                "--history-dir",
                str(history_dir),
                "--output",
                str(output),
            ]
        )
        == 0
    )

    view = json.loads(output.read_text(encoding="utf-8"))
    assert [row["run_id"] for row in view["history"]] == ["run-0", "run-1"]
    assert not list(output.parent.glob("*.tmp"))


def test_cli_reports_unreadable_input(tmp_path):
    output = tmp_path / "view.json"
    assert main([str(tmp_path / "missing.json"), "--output", str(output)]) == 2
    assert not output.exists()


def test_streamlit_component_contract(monkeypatch):
    source = os.environ.get("ST_TEST_UI_SRC")
    if not source or not Path(source).is_dir():
        pytest.skip("ST_TEST_UI_SRC 未设置；跳过 Streamlit 组件契约验证")
    monkeypatch.syspath_prepend(source)

    from st_test_ui.charts import latency_stats, status_distribution
    from st_test_ui.history import history_deltas
    from st_test_ui.status_display import count_by_status

    view = build_view(
        make_payload(),
        history_payloads=[make_payload("run-0", "2026-10-28T10:00:00+00:00")],
    ).payload

    counts = count_by_status(view["results"])
    assert counts == {"passed": 1, "failed": 1, "error": 1, "skipped": 1}

    stats = latency_stats(view["results"])
    assert stats["p95"] == pytest.approx(380.0)
    assert len(status_distribution(view["results"])) == 4

    rows = history_deltas(view["history"])
    assert rows[0]["run_id"] == "run-0"
    assert rows[0]["pass_rate_delta"] is None
    assert rows[1]["run_id"] == "run-1"


def test_streamlit_viewer_renders_without_exception(monkeypatch, tmp_path):
    source = os.environ.get("ST_TEST_UI_SRC")
    if not source or not Path(source).is_dir():
        pytest.skip("ST_TEST_UI_SRC 未设置；跳过 Streamlit 渲染冒烟")
    pytest.importorskip("streamlit")
    monkeypatch.syspath_prepend(source)

    from streamlit.testing.v1 import AppTest

    view_path = tmp_path / "view.json"
    view_path.write_text(
        json.dumps(build_view(make_payload()).payload), encoding="utf-8"
    )
    monkeypatch.setenv("LATC_STREAMLIT_VIEW", str(view_path))

    app = AppTest.from_file(
        str(PROJECT_ROOT / "integrations" / "streamlit" / "viewer.py")
    )
    app.run(timeout=30)

    assert not app.exception
