"""Arm 623: a placement run files the decode rates its probes read."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

CHECKER = Path(__file__).resolve().parents[1] / "scripts/check_release_state.py"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location("checker_under_test", CHECKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def arm(checked):
    return checked._a_placement_run_files_the_rates_its_probes_read_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def _row(index, rate):
    return {"i": index, "decode_tok_s": rate, "placement": {"t0": 3}}


def _run(rates, values):
    return {"rows": [_row(i, r) for i, r in enumerate(rates)], "values": values}


def test_a_series_that_matches_its_probes_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run([17.39, 17.24], [17.39, 17.24]))) == []


def test_an_empty_run_files_an_empty_series(arm, tmp_path):
    assert arm(_record(tmp_path, {"rows": [], "values": []})) == []


def test_a_value_that_differs_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([17.39, 17.24], [17.39, 16.99])))
    assert len(bad) == 1
    assert "position 1 files 16.99 where probe 1 reads 17.24" in bad[0]


def test_a_series_one_short_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([17.39, 17.24], [17.39])))
    assert len(bad) == 1
    assert "it files 1 rates over 2 probe readings" in bad[0]


def test_a_series_one_long_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([17.39], [17.39, 17.24])))
    assert len(bad) == 1
    assert "it files 2 rates over 1 probe readings" in bad[0]


def test_a_series_in_another_order_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([17.39, 17.24], [17.24, 17.39])))
    assert len(bad) == 1
    assert "position 0 files 17.24 where probe 0 reads 17.39" in bad[0]


def test_two_disagreeing_runs_are_both_reported(arm, tmp_path):
    root = _record(tmp_path, _run([17.39], [16.99]), run="000001")
    _record(root, _run([17.39], [16.99]), run="000002")
    assert len(arm(root)) == 2


def test_a_run_with_a_probe_that_reads_no_rate_is_skipped(arm, tmp_path):
    doc = {"rows": [{"i": 0, "placement": {"t0": 3}}], "values": [17.39]}
    assert arm(_record(tmp_path, doc)) == []


def test_a_run_whose_series_is_not_a_list_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"rows": [_row(0, 17.39)], "values": 17.39})) == []


def test_a_run_without_rows_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"values": [17.39]})) == []


def test_a_top_level_list_payload_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "b1_step_placement_unpinned.json").write_text(
        json.dumps([_run([17.39], [16.99])]), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_tree_without_gates_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_an_unreadable_file_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "b1_step_placement_unpinned.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_series_with_a_boolean_value_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"rows": [_row(0, 17.39)], "values": [True]})) == []


def test_a_whole_number_rate_matches_its_float(arm, tmp_path):
    assert arm(_record(tmp_path, _run([17.0], [17]))) == []


def test_a_row_that_is_not_an_object_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"rows": ["nope"], "values": [17.39]})) == []


def test_the_message_names_the_run_it_reads(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([17.39], [16.99]), run="083004"))
    assert len(bad) == 1
    assert bad[0].startswith("083004/b1_step_placement_unpinned.json:")
