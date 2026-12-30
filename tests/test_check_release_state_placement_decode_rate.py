"""Arm 621: a placement probe files a decode rate above zero."""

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
    return checked._a_placement_probe_reads_a_positive_decode_rate_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    doc = payload if isinstance(payload, dict) else {"probes": payload}
    (gate / name).write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def _probe(index, rate):
    return {"i": index, "decode_tok_s": rate, "placement": {"t0": 3}}


def test_a_positive_rate_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, 17.39)])) == []


def test_a_whole_rate_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, 18)])) == []


def test_a_zero_rate_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0, 0)]))
    assert len(bad) == 1
    assert "decode_tok_s=0, not a rate above zero" in bad[0]


def test_a_negative_rate_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0, -1.5)]))
    assert len(bad) == 1
    assert "decode_tok_s=-1.5" in bad[0]


def test_a_break_names_the_probe(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(6, 0.0)]))
    assert "probe 6" in bad[0]


def test_a_break_names_the_file(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0, 0)]))
    assert "000001/b1_step_placement_unpinned.json" in bad[0]


def test_one_break_per_offending_probe(arm, tmp_path):
    payload = [_probe(0, 0), _probe(1, 17.0), _probe(2, -2.0)]
    assert len(arm(_record(tmp_path, payload))) == 2


def test_a_missing_gates_directory_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_a_block_without_a_placement_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [{"i": 0, "decode_tok_s": 0}])) == []


def test_a_block_without_a_rate_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [{"i": 0, "placement": {"t0": 3}}])) == []


def test_a_text_rate_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [{"i": 0, "decode_tok_s": "0", "placement": {"t0": 3}}])) == []


def test_a_boolean_rate_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [{"i": 0, "decode_tok_s": True, "placement": {"t0": 3}}])) == []


def test_a_null_rate_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [{"i": 0, "decode_tok_s": None, "placement": {"t0": 3}}])) == []


def test_a_second_file_is_judged_apart(arm, tmp_path):
    _record(tmp_path, [_probe(0, 17.0)], run="000001")
    bad = arm(_record(tmp_path, [_probe(0, 0)], run="000002", name="b2_step_placement_pinned.json"))
    assert len(bad) == 1
    assert "000002/b2_step_placement_pinned.json" in bad[0]


def test_two_offending_probes_in_two_files_are_both_reported(arm, tmp_path):
    _record(tmp_path, [_probe(0, 0)], run="000001")
    bad = arm(_record(tmp_path, [_probe(0, -1)], run="000002", name="b2_step_placement_pinned.json"))
    assert len(bad) == 2


def test_ignored_blocks_do_not_hide_a_break(arm, tmp_path):
    payload = [_probe(0, 17.0), {"i": 1, "decode_tok_s": "x", "placement": {"t0": 3}}, _probe(2, 0)]
    assert len(arm(_record(tmp_path, payload))) == 1


def test_a_long_run_of_positive_rates_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(index, 15.0 + index) for index in range(20)])) == []
