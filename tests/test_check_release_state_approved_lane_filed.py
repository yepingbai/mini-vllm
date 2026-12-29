"""Arm 589: the lane a filing approves is one that filed."""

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
    return module._an_approved_lane_is_one_that_filed_unbound


def _tree(tmp_path: Path, record=None, raw=None) -> Path:
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(
        raw if raw is not None else json.dumps(record), encoding="utf-8"
    )
    return tmp_path


def test_an_approved_lane_among_the_filed_ones_passes(arm, tmp_path):
    root = _tree(tmp_path, {"approved_lane": "lane1", "filed_lanes": [{"lane": "lane1"}]})
    assert arm(root) == []


def test_a_bare_string_entry_names_its_lane(arm, tmp_path):
    root = _tree(tmp_path, {"approved_lane": "lane3", "filed_lanes": ["lane3"]})
    assert arm(root) == []


def test_a_mixture_of_shapes_names_the_lane(arm, tmp_path):
    root = _tree(
        tmp_path,
        {"approved_lane": "lane2", "filed_lanes": ["lane1", {"lane": "lane2"}]},
    )
    assert arm(root) == []


def test_an_approved_lane_that_did_not_file_breaks(arm, tmp_path):
    root = _tree(tmp_path, {"approved_lane": "lane7", "filed_lanes": [{"lane": "lane1"}]})
    bad = arm(root)
    assert len(bad) == 1
    assert "lane7" in bad[0] and "lane1" in bad[0]


def test_the_break_names_the_run_it_was_read_from(arm, tmp_path):
    root = _tree(tmp_path, {"approved_lane": "lane7", "filed_lanes": ["lane1"]})
    assert "gates/000001/proposals.json" in arm(root)[0]


def test_a_filing_with_no_filed_lanes_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, {"approved_lane": "lane7"})) == []


def test_a_filed_lanes_value_that_is_not_a_list_is_not_judged(arm, tmp_path):
    root = _tree(tmp_path, {"approved_lane": "lane7", "filed_lanes": {"lane1": 1}})
    assert arm(root) == []


def test_a_filing_without_an_approved_lane_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, {"filed_lanes": ["lane1"]})) == []


def test_an_approved_lane_that_is_not_a_string_is_not_judged(arm, tmp_path):
    root = _tree(tmp_path, {"approved_lane": 7, "filed_lanes": ["lane1"]})
    assert arm(root) == []


def test_entries_of_neither_shape_are_not_judged(arm, tmp_path):
    root = _tree(tmp_path, {"approved_lane": "lane1", "filed_lanes": [7, {"id": "x"}, {"lane": "lane1"}]})
    assert arm(root) == []


def test_an_empty_filed_list_breaks_an_approval(arm, tmp_path):
    root = _tree(tmp_path, {"approved_lane": "lane1", "filed_lanes": []})
    bad = arm(root)
    assert len(bad) == 1 and "none" in bad[0]


def test_a_body_that_is_not_an_object_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, raw="[]")) == []


def test_a_body_that_is_not_json_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, raw="{not json")) == []


def test_a_tree_without_gates_reports_nothing(arm, tmp_path):
    assert arm(tmp_path) == []


def test_reading_twice_gives_the_same_answer(arm, tmp_path):
    root = _tree(tmp_path, {"approved_lane": "lane7", "filed_lanes": ["lane1"]})
    assert arm(root) == arm(root)


def test_each_breaking_filing_is_reported(arm, tmp_path):
    for name in ("000001", "000002"):
        gate = tmp_path / "benchmarks/results/gates" / name
        gate.mkdir(parents=True)
        (gate / "proposals.json").write_text(
            json.dumps({"approved_lane": "lane7", "filed_lanes": ["lane1"]}), encoding="utf-8"
        )
    assert len(arm(tmp_path)) == 2


def test_a_clean_filing_beside_a_breaking_one_is_not_reported(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000002"
    gate.mkdir(parents=True)
    (gate / "proposals.json").write_text(
        json.dumps({"approved_lane": "lane9", "filed_lanes": ["lane9"]}), encoding="utf-8"
    )
    root = _tree(tmp_path, {"approved_lane": "lane7", "filed_lanes": ["lane1"]})
    bad = arm(root)
    assert len(bad) == 1 and "gates/000001/proposals.json" in bad[0]


def test_the_arm_reads_the_real_tree_clean(arm):
    assert arm(Path(__file__).resolve().parents[1]) == []
