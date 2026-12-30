"""Arm 635: a placement probe keeps the pin state the run it belongs to states."""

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
    return checked._a_placement_probe_keeps_the_pin_state_its_run_states_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def _run(held, flags):
    return {"pinned": held, "rows": [{"i": i, "pinned": flag} for i, flag in enumerate(flags)]}


def test_a_run_whose_rows_keep_its_flag_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run(False, [False, False]))) == []


def test_a_pinned_run_whose_rows_all_say_pinned_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run(True, [True, True, True]), name="b1_step_placement_pinned.json")) == []


def test_one_row_that_says_pinned_under_an_unpinned_run_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(False, [False, True])))
    assert len(bad) == 1
    assert "probe 1 states pinned True but the run states pinned False" in bad[0]


def test_one_row_that_says_unpinned_under_a_pinned_run_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(True, [True, False]), name="b1_step_placement_pinned.json"))
    assert len(bad) == 1
    assert "probe 1 states pinned False but the run states pinned True" in bad[0]


def test_every_row_that_differs_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(False, [True, False, True])))
    assert len(bad) == 2


def test_the_message_names_the_gate_directory(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(False, [True]), run="083004"))
    assert len(bad) == 1
    assert bad[0].startswith("083004/b1_step_placement_unpinned.json: ")


def test_a_run_whose_rows_are_not_a_list_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"pinned": False, "rows": 3})) == []


def test_a_run_with_no_rows_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"pinned": False, "rows": []})) == []


def test_a_run_whose_flag_is_not_a_boolean_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"pinned": None, "rows": [{"i": 0, "pinned": True}]})) == []


def test_a_run_whose_flag_is_a_word_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"pinned": "no", "rows": [{"i": 0, "pinned": True}]})) == []


def test_a_row_whose_flag_is_not_a_boolean_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run(False, [None, False]))) == []


def test_a_row_that_is_not_a_mapping_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"pinned": False, "rows": ["probe", {"i": 1, "pinned": False}]})) == []


def test_a_row_without_a_number_is_reported_by_its_position(arm, tmp_path):
    bad = arm(_record(tmp_path, {"pinned": False, "rows": [{"pinned": True}]}))
    assert len(bad) == 1
    assert "probe 0 states pinned True" in bad[0]


def test_a_row_number_that_is_not_whole_is_reported_by_its_position(arm, tmp_path):
    bad = arm(_record(tmp_path, {"pinned": False, "rows": [{"i": True, "pinned": True}]}))
    assert len(bad) == 1
    assert "probe 0 states pinned True" in bad[0]


def test_a_top_level_list_payload_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000002"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "b1_step_placement_unpinned.json").write_text(json.dumps([[1, 2]]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_document_without_a_run_flag_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"rows": [{"i": 0, "pinned": True}]})) == []


def test_one_bad_run_among_good_ones_is_reported_once(arm, tmp_path):
    _record(tmp_path, _run(False, [False, False]), run="000003")
    _record(tmp_path, _run(True, [True]), run="000004", name="c1_pinned.json")
    bad = arm(_record(tmp_path, _run(False, [False, True]), run="000005", name="d1_other.json"))
    assert len(bad) == 1
    assert bad[0].startswith("000005/d1_other.json: ")
