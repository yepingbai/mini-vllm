"""Arm 588: a lane filing after the decision must be declared late."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

CHECKER = Path(__file__).resolve().parents[1] / "scripts/check_release_state.py"


@pytest.fixture(scope="module")
def arm():
    spec = importlib.util.spec_from_file_location("checker_under_test", CHECKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._a_lane_filing_after_the_decision_is_declared_unbound


def _tree(tmp_path: Path, record=None, raw=None) -> Path:
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals_decision.json").write_text(
        raw if raw is not None else json.dumps(record), encoding="utf-8"
    )
    return tmp_path


BASE = {"decided_at": "2026-12-13T00:32:42+08:00", "late_filed": []}


def test_a_lane_that_filed_before_the_decision_passes(arm, tmp_path):
    root = _tree(tmp_path, {**BASE, "filed_clocks": {"lane1": "00:20:46"}})
    assert arm(root) == []


def test_a_lane_that_filed_at_the_decision_second_passes(arm, tmp_path):
    root = _tree(tmp_path, {**BASE, "filed_clocks": {"lane1": "00:32:42"}})
    assert arm(root) == []


def test_a_lane_after_the_decision_breakes_when_undeclared(arm, tmp_path):
    root = _tree(tmp_path, {**BASE, "filed_clocks": {"lane4": "00:49:15"}})
    bad = arm(root)
    assert len(bad) == 1
    assert "lane4" in bad[0] and "00:49:15" in bad[0] and "00:32:42" in bad[0]


def test_the_break_names_the_run_it_was_read_from(arm, tmp_path):
    root = _tree(tmp_path, {**BASE, "filed_clocks": {"lane4": "00:49:15"}})
    assert "gates/000001/proposals_decision.json" in arm(root)[0]


def test_a_declared_late_lane_passes(arm, tmp_path):
    record = {
        "decided_at": "2026-12-13T00:32:42+08:00",
        "filed_clocks": {"lane4": "00:49:15"},
        "late_filed": ["023757-lane4-a110-subset"],
    }
    assert arm(_tree(tmp_path, record)) == []


def test_a_declaration_that_names_another_lane_does_not_cover(arm, tmp_path):
    record = {
        "decided_at": "2026-12-13T00:32:42+08:00",
        "filed_clocks": {"lane4": "00:49:15"},
        "late_filed": ["023757-lane7-a110-subset"],
    }
    assert len(arm(_tree(tmp_path, record))) == 1


def test_a_mapping_late_list_declares_by_its_keys(arm, tmp_path):
    record = {
        "decided_at": "2026-12-13T00:32:42+08:00",
        "filed_clocks": {"lane4": "00:49:15"},
        "late_filed": {"lane4": "19:46"},
    }
    assert arm(_tree(tmp_path, record)) == []


def test_a_bare_string_late_list_declares(arm, tmp_path):
    record = {
        "decided_at": "2026-12-13T00:32:42+08:00",
        "filed_clocks": {"lane4": "00:49:15"},
        "late_filed": "lane4 filed late",
    }
    assert arm(_tree(tmp_path, record)) == []


def test_a_record_without_filed_clocks_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, {"decided_at": "00:32:42"})) == []


def test_a_filed_clocks_value_that_is_not_a_mapping_is_not_judged(arm, tmp_path):
    root = _tree(tmp_path, {**BASE, "filed_clocks": ["lane4", "00:49:15"]})
    assert arm(root) == []


def test_a_lane_value_that_is_not_a_string_is_not_judged(arm, tmp_path):
    root = _tree(tmp_path, {**BASE, "filed_clocks": {"lane4": 1234}})
    assert arm(root) == []


def test_a_lane_stamp_without_a_clock_is_not_judged(arm, tmp_path):
    root = _tree(tmp_path, {**BASE, "filed_clocks": {"lane4": "late"}})
    assert arm(root) == []


def test_a_decision_without_a_clock_is_not_judged(arm, tmp_path):
    root = _tree(tmp_path, {"decided_at": "2026-12-13", "filed_clocks": {"lane4": "00:49:15"}})
    assert arm(root) == []


def test_a_record_without_a_decision_stamp_is_not_judged(arm, tmp_path):
    root = _tree(tmp_path, {"filed_clocks": {"lane4": "00:49:15"}})
    assert arm(root) == []


def test_a_body_that_is_not_json_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, raw="{not json")) == []


def test_a_tree_without_gates_reports_nothing(arm, tmp_path):
    assert arm(tmp_path) == []


def test_each_undeclared_lane_is_reported(arm, tmp_path):
    root = _tree(tmp_path, {**BASE, "filed_clocks": {"lane1": "00:40:00", "lane2": "00:50:00"}})
    assert len(arm(root)) == 2


def test_the_arm_reads_the_real_tree_clean(arm):
    assert arm(Path(__file__).resolve().parents[1]) == []
