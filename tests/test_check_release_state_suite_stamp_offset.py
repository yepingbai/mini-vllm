"""Tests for the arm reading a suite record's ``recorded_at`` offset."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path


def _load_checker():
    path = Path(__file__).resolve().parents[1] / "scripts" / "check_release_state.py"
    spec = importlib.util.spec_from_file_location("check_release_state_suite_stamp", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


arm = getattr(
    _load_checker(),
    "_a_suite_stamp_names_the_offset_it_ran_in" + "_unbound",
)


def _write(root: Path, run: str, doc: object) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "pytest.json").write_text(json.dumps(doc), encoding="utf-8")


def test_an_offset_with_a_colon_is_a_stamp(tmp_path):
    _write(tmp_path, "010101", {"recorded_at": "2026-12-29T22:44:01+08:00"})
    assert arm(tmp_path) == []


def test_a_zulu_stamp_is_a_stamp(tmp_path):
    _write(tmp_path, "010101", {"recorded_at": "2026-12-29T14:44:01Z"})
    assert arm(tmp_path) == []


def test_an_offset_without_a_colon_is_a_stamp(tmp_path):
    _write(tmp_path, "010101", {"recorded_at": "2026-12-29 22:44:01+0800"})
    assert arm(tmp_path) == []


def test_a_negative_offset_is_a_stamp(tmp_path):
    _write(tmp_path, "010101", {"recorded_at": "2026-12-29T09:44:01-05:00"})
    assert arm(tmp_path) == []


def test_surrounding_space_does_not_hide_the_offset(tmp_path):
    _write(tmp_path, "010101", {"recorded_at": "  2026-12-29T22:44:01+08:00  "})
    assert arm(tmp_path) == []


def test_a_naive_stamp_is_reported(tmp_path):
    _write(tmp_path, "010101", {"recorded_at": "2026-12-29T22:44:01"})
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "010101" in problems[0]
    assert "2026-12-29T22:44:01" in problems[0]


def test_a_date_alone_is_reported(tmp_path):
    _write(tmp_path, "010101", {"recorded_at": "2026-12-29"})
    assert len(arm(tmp_path)) == 1


def test_an_empty_stamp_is_reported(tmp_path):
    _write(tmp_path, "010101", {"recorded_at": ""})
    assert len(arm(tmp_path)) == 1


def test_a_record_without_a_stamp_is_not_judged(tmp_path):
    _write(tmp_path, "010101", {"passed": 3})
    assert arm(tmp_path) == []


def test_a_stamp_that_is_not_a_string_is_not_judged(tmp_path):
    _write(tmp_path, "010101", {"recorded_at": 20261229})
    assert arm(tmp_path) == []


def test_a_null_stamp_is_not_judged(tmp_path):
    _write(tmp_path, "010101", {"recorded_at": None})
    assert arm(tmp_path) == []


def test_a_list_document_is_not_judged(tmp_path):
    _write(tmp_path, "010101", ["2026-12-29T22:44:01"])
    assert arm(tmp_path) == []


def test_an_unreadable_file_is_skipped(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "010101"
    gates.mkdir(parents=True)
    (gates / "pytest.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_two_naive_stamps_are_two_problems(tmp_path):
    _write(tmp_path, "010101", {"recorded_at": "2026-12-29T22:44:01"})
    _write(tmp_path, "020202", {"recorded_at": "2026-12-29T22:45:01"})
    problems = arm(tmp_path)
    assert len(problems) == 2
    assert "010101" in problems[0] and "020202" in problems[1]


def test_a_good_record_beside_a_naive_one_reports_only_the_naive(tmp_path):
    _write(tmp_path, "010101", {"recorded_at": "2026-12-29T22:44:01+08:00"})
    _write(tmp_path, "020202", {"recorded_at": "2026-12-29T22:45:01"})
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "020202" in problems[0]


def test_the_message_names_the_file(tmp_path):
    _write(tmp_path, "010101", {"recorded_at": "2026-12-29T22:44:01"})
    assert problems_path(arm(tmp_path)[0]) == "gates/010101/pytest.json"


def problems_path(message: str) -> str:
    return message.split(":")[0]


def test_a_tree_without_gates_is_silent(tmp_path):
    assert arm(tmp_path) == []


def test_the_real_tree_is_silent():
    root = Path(__file__).resolve().parents[1]
    assert arm(root) == []
