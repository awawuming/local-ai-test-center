"""Distinct run identities survive report-export filename normalization."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import re

import pytest

from integrations.report_adapter import AdaptedRun, write_adapted_run

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("left,right", [("a/b", "a b"), ("结果甲", "结果乙"), ("Run", "run"), ("x", "x.")])
def test_distinct_ids_keep_distinct_files(tmp_path, left, right):
    a, b = [write_adapted_run(AdaptedRun({"run_id": v}), tmp_path) for v in (left, right)]
    assert a.name.casefold() != b.name.casefold()
    assert [json.loads(p.read_text(encoding="utf-8"))["run_id"] for p in (a, b)] == [left, right]


@pytest.mark.parametrize("run_id", ["NUL.txt", "COM1", "." * 120 + "x", "a" * 900, "../日志"])
def test_name_is_portable_and_deterministic(tmp_path, run_id):
    p = write_adapted_run(AdaptedRun({"run_id": run_id}), tmp_path)
    assert p.parent == tmp_path
    assert re.fullmatch(r"run-[A-Za-z0-9_.-]{1,48}-[a-f0-9]{64}\.json", p.name)
    assert p.name.endswith(sha256(run_id.encode("utf-8")).hexdigest() + ".json")
    assert p == write_adapted_run(AdaptedRun({"run_id": run_id}), tmp_path)


def test_same_id_concurrent_reexport_writes_one_whole_document(tmp_path):
    values = [{"run_id": "same", "value": str(i) * 10000} for i in range(20)]
    with ThreadPoolExecutor(max_workers=12) as executor:
        paths = list(executor.map(lambda v: write_adapted_run(AdaptedRun(v), tmp_path), values))
    assert len(set(paths)) == 1
    assert json.loads(paths[0].read_text(encoding="utf-8")) in values
    assert list(tmp_path.iterdir()) == [paths[0]]


def test_failed_replacement_keeps_previous_json_and_cleans_temp(tmp_path, monkeypatch):
    old = AdaptedRun({"run_id": "stable", "count": 1})
    path = write_adapted_run(old, tmp_path)
    def refuse_replacement(self, dest):
        raise PermissionError("simulated replacement failure")
    monkeypatch.setattr(type(path), "replace", refuse_replacement)
    with pytest.raises(PermissionError):
        write_adapted_run(AdaptedRun({"run_id": "stable", "count": 2}), tmp_path)
    assert json.loads(path.read_text(encoding="utf-8")) == old.payload
    assert list(tmp_path.iterdir()) == [path]
