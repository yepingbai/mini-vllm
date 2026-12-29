"""Arm 607: a proposal ledger counts the lanes that returned nothing."""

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
    return checked._a_proposal_ledger_counts_the_lanes_that_returned_nothing_unbound


def _record(tmp_path: Path, payload, run="000001"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def _lanes(n=8):
    return [{"id": f"lane{i}"} for i in range(n)]


def test_a_full_roster_passes(arm, tmp_path):
    payload = {"returned": 8, "no_proposal_returned": [], "lanes": _lanes(8)}
    assert arm(_record(tmp_path, payload)) == []


def test_one_absent_lane_passes(arm, tmp_path):
    payload = {"returned": 7, "no_proposal_returned": ["laneE"], "lanes": _lanes(8)}
    assert arm(_record(tmp_path, payload)) == []


def test_two_absent_lanes_pass(arm, tmp_path):
    payload = {"returned": 6, "no_proposal_returned": ["a", "b"], "lanes": _lanes(8)}
    assert arm(_record(tmp_path, payload)) == []


def test_a_full_count_with_an_absent_lane_breaks(arm, tmp_path):
    payload = {"returned": 8, "no_proposal_returned": ["laneE"], "lanes": _lanes(8)}
    bad = arm(_record(tmp_path, payload))
    assert len(bad) == 1
    assert "returned 8 of 8 lanes and names 1" in bad[0]


def test_a_short_count_with_no_absent_lane_breaks(arm, tmp_path):
    payload = {"returned": 6, "no_proposal_returned": [], "lanes": _lanes(8)}
    assert len(arm(_record(tmp_path, payload))) == 1


def test_one_name_beside_seven_of_nine_breaks(arm, tmp_path):
    payload = {"returned": 7, "no_proposal_returned": ["a"], "lanes": _lanes(9)}
    assert len(arm(_record(tmp_path, payload))) == 1


def test_the_message_names_the_run(arm, tmp_path):
    payload = {"returned": 1, "no_proposal_returned": [], "lanes": _lanes(2)}
    bad = arm(_record(tmp_path, payload, run="121212"))
    assert "121212/proposals.json" in bad[0]


def test_a_nine_lane_roster_passes(arm, tmp_path):
    payload = {"returned": 8, "no_proposal_returned": ["laneI"], "lanes": _lanes(9)}
    assert arm(_record(tmp_path, payload)) == []


def test_a_null_absent_list_is_not_judged(arm, tmp_path):
    payload = {"returned": 8, "no_proposal_returned": None, "lanes": _lanes(8)}
    assert arm(_record(tmp_path, payload)) == []


def test_a_missing_absent_list_is_not_judged(arm, tmp_path):
    payload = {"returned": 8, "lanes": _lanes(8)}
    assert arm(_record(tmp_path, payload)) == []


def test_a_missing_roster_is_not_judged(arm, tmp_path):
    payload = {"returned": 8, "no_proposal_returned": []}
    assert arm(_record(tmp_path, payload)) == []


def test_a_word_count_is_not_judged(arm, tmp_path):
    payload = {"returned": "eight", "no_proposal_returned": [], "lanes": _lanes(8)}
    assert arm(_record(tmp_path, payload)) == []


def test_a_boolean_count_is_not_judged(arm, tmp_path):
    payload = {"returned": True, "no_proposal_returned": [], "lanes": _lanes(1)}
    assert arm(_record(tmp_path, payload)) == []


def test_an_absent_list_that_is_not_a_list_is_not_judged(arm, tmp_path):
    payload = {"returned": 7, "no_proposal_returned": "laneE", "lanes": _lanes(8)}
    assert arm(_record(tmp_path, payload)) == []


def test_a_tree_without_gates_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_two_ledgers_report_two_breaks(arm, tmp_path):
    _record(tmp_path, {"returned": 8, "no_proposal_returned": ["x"], "lanes": _lanes(8)}, run="000001")
    _record(tmp_path, {"returned": 5, "no_proposal_returned": [], "lanes": _lanes(8)}, run="000002")
    assert len(arm(tmp_path)) == 2


def test_one_balanced_and_one_unbalanced_report_one_break(arm, tmp_path):
    _record(tmp_path, {"returned": 7, "no_proposal_returned": ["x"], "lanes": _lanes(8)}, run="000001")
    _record(tmp_path, {"returned": 5, "no_proposal_returned": [], "lanes": _lanes(8)}, run="000002")
    assert len(arm(tmp_path)) == 1


def test_the_arm_is_named_in_the_report(arm):
    source = CHECKER.read_text(encoding="utf-8")
    assert "bad_a_proposal_ledger_counts_the_lanes_that_returned_nothing," in source
    assert arm.__name__.endswith("_unbound")
