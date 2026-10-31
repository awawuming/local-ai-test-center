"""Optional Streamlit viewer for core results adapted by streamlit_adapter.

Run through ``integrations/streamlit/run.ps1`` so the hardened network defaults
and the ``st_test_ui`` import path are applied. The viewer reads a JSON file
produced by ``python -m integrations.streamlit_adapter``; it never calls a
model or reads credentials.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import streamlit as st

from st_test_ui import charts, history, json_viewer, status_display

DEFAULT_VIEW = Path(__file__).resolve().parents[2] / "reports" / "streamlit-view.json"

st.set_page_config(
    page_title="本地 AI 测试结果",
    page_icon=":material/monitoring:",
    layout="wide",
)

view_path = Path(os.environ.get("LATC_STREAMLIT_VIEW", DEFAULT_VIEW))
st.sidebar.caption(f"数据文件：{view_path}")

if not view_path.is_file():
    st.error(
        "找不到视图数据。请先运行："
        "`python -m integrations.streamlit_adapter reports/web-results.json`"
    )
    st.stop()

try:
    view = json.loads(view_path.read_text(encoding="utf-8"))
    results = view["results"]
    history_rows = view["history"]
except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError) as exc:
    st.error(f"视图数据无法读取：{exc}")
    st.stop()

run = view.get("run", {})
st.title("本地 AI 测试结果")
st.caption(f"运行 {run.get('run_id', '未知')} · {run.get('finished_at', '未知')}")

status_display.render_status_summary(results)

charts_tab, history_tab, raw_tab = st.tabs(["统计图表", "历史记录", "原始数据"])
with charts_tab:
    if history_rows:
        charts.render_charts(results, history_rows)
    else:
        st.info("没有历史数据，无法绘制趋势；请使用 streamlit_adapter 生成视图。")
with history_tab:
    history.render_history(history_rows)
with raw_tab:
    json_viewer.render_json_viewer(view, title="转换后的视图数据", key="latc_raw")
