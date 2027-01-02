"""Tests for the arm that makes a decision's lane count its filing's length."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_decision_lane_count_is_the_proposals_it_files_unbound"


def _module():
    spec = importlib.util.spec_from_file_location(
        "release_state_under_test", ROOT / "scripts" / "check_release_state.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def arm():
    return getattr(_module(), ARM)


def _decision(**kw):
    base = {"run_id": "111111", "lane_count": 3, "filed": ["111111-p1", "111111-p2", "111111-p3"]}
    base.update(kw)
    return base


def _tree(tmp_path: Path, run: str = "111111", decision=None) -> Path:
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    if decision is not None:
        (gate / "proposals_decision.json").write_text(json.dumps(decision), encoding="utf-8")
    return tmp_path


def test_a_count_that_matches_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, decision=_decision())) == []


def test_a_count_of_one_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, decision=_decision(lane_count=1, filed=["111111-p1"]))) == []


def test_a_count_of_eight_is_silent(arm, tmp_path):
    ids = [f"111111-p{i}" for i in range(1, 9)]
    assert arm(_tree(tmp_path, decision=_decision(lane_count=8, filed=ids))) == []


def test_a_count_above_the_filing_breaks(arm, tmp_path):
    bad = arm(_tree(tmp_path, decision=_decision(lane_count=8)))
    assert len(bad) == 1 and "111111" in bad[0]


def test_a_count_below_the_filing_breaks(arm, tmp_path):
    bad = arm(_tree(tmp_path, decision=_decision(lane_count=1)))
    assert len(bad) == 1 and "111111" in bad[0]


def test_the_break_states_both_numbers(arm, tmp_path):
    bad = arm(_tree(tmp_path, decision=_decision(lane_count=8)))[0]
    assert "8" in bad and "3" in bad


def test_a_decision_without_a_count_is_skipped(arm, tmp_path):
    doc = _decision()
    del doc["lane_count"]
    assert arm(_tree(tmp_path, decision=doc)) == []


def test_a_count_that_is_not_an_integer_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, decision=_decision(lane_count="8"))) == []


def test_a_boolean_count_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, decision=_decision(lane_count=True))) == []


def test_a_decision_without_a_filing_is_skipped(arm, tmp_path):
    doc = _decision()
    del doc["filed"]
    assert arm(_tree(tmp_path, decision=doc)) == []


def test_an_empty_filing_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, decision=_decision(lane_count=8, filed=[]))) == []


def test_a_filing_that_is_not_a_list_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, decision=_decision(lane_count=8, filed="111111-p1"))) == []


def test_a_record_that_is_not_an_object_is_skipped(arm, tmp_path):
    root = _tree(tmp_path)
    gate = root / "benchmarks" / "results" / "gates" / "111111"
    (gate / "proposals_decision.json").write_text("[]", encoding="utf-8")
    assert arm(root) == []


def test_a_tree_without_gates_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks").mkdir()
    assert arm(tmp_path) == []


def test_an_unrelated_gate_directory_is_ignored(arm, tmp_path):
    root = _tree(tmp_path, decision=_decision(lane_count=8))
    other = root / "benchmarks" / "results" / "gates" / "222222"
    other.mkdir(parents=True)
    (other / "pytest.json").write_text(json.dumps({"run_id": "222222"}), encoding="utf-8")
    assert len(arm(root)) == 1


def test_the_archive_holds_no_break(arm):
    assert arm(ROOT) == []


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_decision_lane_count_is_the_proposals_it_files = "
        "_decision_lane_count_is_the_proposals_it_files_unbound(root)\n"
    ) in source
    assert "a decision states a lane count its filing does not: " in source
    assert arm(_tree(tmp_path, decision=_decision())) == []
