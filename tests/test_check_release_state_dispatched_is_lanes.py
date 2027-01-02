"""Tests for the arm reading a filing's dispatched count against its lanes."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path


def _load_checker():
    path = Path(__file__).resolve().parents[1] / "scripts" / "check_release_state.py"
    spec = importlib.util.spec_from_file_location("check_release_state_dispatched", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


arm = getattr(
    _load_checker(),
    "_a_dispatched_count_is_the_lanes_its_file_lists" + "_unbound",
)


def _write(root: Path, run: str, doc: object) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "proposals.json").write_text(json.dumps(doc), encoding="utf-8")


def test_agreeing_count_is_quiet(tmp_path):
    _write(tmp_path, "010101", {"dispatched": 8, "lanes": ["a"] * 8})
    assert arm(tmp_path) == []


def test_zero_lanes_is_quiet(tmp_path):
    _write(tmp_path, "010101", {"dispatched": 0, "lanes": []})
    assert arm(tmp_path) == []


def test_one_lane_is_quiet(tmp_path):
    _write(tmp_path, "010101", {"dispatched": 1, "lanes": ["laneA"]})
    assert arm(tmp_path) == []


def test_a_short_list_is_reported(tmp_path):
    _write(tmp_path, "010101", {"dispatched": 8, "lanes": ["a", "b"]})
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "010101" in problems[0]


def test_a_long_list_is_reported(tmp_path):
    _write(tmp_path, "010101", {"dispatched": 2, "lanes": ["a", "b", "c"]})
    assert len(arm(tmp_path)) == 1


def test_the_message_names_the_count(tmp_path):
    _write(tmp_path, "010101", {"dispatched": 8, "lanes": ["a"]})
    assert "8" in arm(tmp_path)[0]


def test_the_message_names_the_list_length(tmp_path):
    _write(tmp_path, "010101", {"dispatched": 3, "lanes": ["a"]})
    assert "1" in arm(tmp_path)[0]


def test_the_message_names_the_run(tmp_path):
    _write(tmp_path, "021650", {"dispatched": 4, "lanes": []})
    assert "021650" in arm(tmp_path)[0]


def test_a_missing_count_is_not_judged(tmp_path):
    _write(tmp_path, "010101", {"lanes": ["a", "b"]})
    assert arm(tmp_path) == []


def test_a_missing_lane_list_is_not_judged(tmp_path):
    _write(tmp_path, "010101", {"dispatched": 8})
    assert arm(tmp_path) == []


def test_a_string_count_is_not_judged(tmp_path):
    _write(tmp_path, "010101", {"dispatched": "8", "lanes": ["a"]})
    assert arm(tmp_path) == []


def test_a_boolean_count_is_not_judged(tmp_path):
    _write(tmp_path, "010101", {"dispatched": True, "lanes": ["a"]})
    assert arm(tmp_path) == []


def test_a_lane_dict_is_not_judged(tmp_path):
    _write(tmp_path, "010101", {"dispatched": 2, "lanes": {"a": 1, "b": 2}})
    assert arm(tmp_path) == []


def test_a_null_count_is_not_judged(tmp_path):
    _write(tmp_path, "010101", {"dispatched": None, "lanes": ["a"]})
    assert arm(tmp_path) == []


def test_a_bare_list_document_is_not_judged(tmp_path):
    _write(tmp_path, "010101", [{"dispatched": 8, "lanes": ["a"]}])
    assert arm(tmp_path) == []


def test_a_missing_gates_dir_is_quiet(tmp_path):
    assert arm(tmp_path) == []


def test_two_filings_are_both_reported(tmp_path):
    _write(tmp_path, "010101", {"dispatched": 8, "lanes": []})
    _write(tmp_path, "010102", {"dispatched": 4, "lanes": ["a"]})
    assert len(arm(tmp_path)) == 2


def test_one_off_filing_among_quiet_ones_is_reported(tmp_path):
    _write(tmp_path, "010101", {"dispatched": 8, "lanes": ["a"] * 8})
    _write(tmp_path, "010102", {"dispatched": 8, "lanes": []})
    _write(tmp_path, "010103", {"lanes": []})
    problems = arm(tmp_path)
    assert len(problems) == 1 and "010102" in problems[0]
