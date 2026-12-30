"""Arm 638: a placement run's step falls -- its pre level is above its post level."""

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
    return checked._a_placement_run_states_its_step_as_a_fall_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def _run(pre, post):
    return {"step": {"pre_mean": pre, "post_mean": post}}


def test_a_falling_step_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run(17.28, 17.07))) == []


def test_a_wide_fall_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run(10.0, 1.0))) == []


def test_a_rising_step_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(1.0, 2.0)))
    assert len(bad) == 1
    assert "states pre_mean 1.0 at or below post_mean 2.0" in bad[0]


def test_a_flat_step_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(5.0, 5.0)))
    assert len(bad) == 1
    assert "at or below" in bad[0]


def test_the_message_names_the_gate_directory(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(1.0, 2.0), run="082007"))
    assert len(bad) == 1
    assert bad[0].startswith("082007/b1_step_placement_unpinned.json: ")


def test_a_step_that_is_not_a_mapping_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"step": 1})) == []


def test_a_missing_step_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"values": [1.0, 2.0]})) == []


def test_a_run_without_pre_mean_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"step": {"post_mean": 2.0}})) == []


def test_a_run_without_post_mean_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"step": {"pre_mean": 2.0}})) == []


def test_a_null_post_mean_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run(2.0, None))) == []


def test_a_boolean_mean_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run(True, 2.0))) == []


def test_a_string_mean_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run("2.0", 1.0))) == []


def test_a_top_level_list_payload_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000002"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "b1_step_placement_unpinned.json").write_text(json.dumps([[1, 2]]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_zero_pre_level_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(0.0, 1.0)))
    assert len(bad) == 1


def test_a_negative_pre_level_above_a_negative_post_level_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run(-1.0, -2.0))) == []


def test_one_bad_run_among_good_ones_is_reported_once(arm, tmp_path):
    _record(tmp_path, _run(10.0, 9.0), run="000003")
    _record(tmp_path, _run(9.0, 10.0), run="000004")
    bad = arm(_record(tmp_path, _run(10.0, 9.0), run="000005", name="c1_other.json"))
    assert len(bad) == 1
    assert bad[0].startswith("000004/b1_step_placement_unpinned.json: ")


def test_no_gates_directory_passes(arm, tmp_path):
    assert arm(tmp_path) == []
