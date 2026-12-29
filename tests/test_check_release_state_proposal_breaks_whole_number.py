"""Tests for the arm reading whether a proposal's ``breaks`` is a count."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path


def _load_checker():
    path = Path(__file__).resolve().parents[1] / "scripts" / "check_release_state.py"
    spec = importlib.util.spec_from_file_location("check_release_state_proposal_breaks", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


arm = getattr(
    _load_checker(),
    "_a_proposal_breaks_is_a_whole_number_it_read" + "_unbound",
)


def _write(root: Path, run: str, doc: object) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "proposals.json").write_text(json.dumps(doc), encoding="utf-8")


def test_zero_breaks_is_quiet(tmp_path):
    _write(tmp_path, "010101", {"proposals": [{"id": "010101-p1", "breaks": 0}]})
    assert arm(tmp_path) == []


def test_a_positive_count_is_quiet(tmp_path):
    _write(tmp_path, "010101", {"proposals": [{"id": "p1", "breaks": 12}]})
    assert arm(tmp_path) == []


def test_a_negative_count_is_reported(tmp_path):
    _write(tmp_path, "010101", {"proposals": [{"id": "p1", "breaks": -1}]})
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "010101" in problems[0] and "p1" in problems[0]


def test_a_string_count_is_reported(tmp_path):
    _write(tmp_path, "010101", {"proposals": [{"id": "p1", "breaks": "0"}]})
    assert len(arm(tmp_path)) == 1


def test_a_fraction_is_reported(tmp_path):
    _write(tmp_path, "010101", {"proposals": [{"id": "p1", "breaks": 0.5}]})
    assert len(arm(tmp_path)) == 1


def test_a_boolean_is_reported(tmp_path):
    _write(tmp_path, "010101", {"proposals": [{"id": "p1", "breaks": False}]})
    assert len(arm(tmp_path)) == 1


def test_a_null_count_is_reported(tmp_path):
    _write(tmp_path, "010101", {"proposals": [{"id": "p1", "breaks": None}]})
    assert len(arm(tmp_path)) == 1


def test_a_list_count_is_reported(tmp_path):
    _write(tmp_path, "010101", {"proposals": [{"id": "p1", "breaks": [0]}]})
    assert len(arm(tmp_path)) == 1


def test_a_proposal_without_breaks_is_not_judged(tmp_path):
    _write(tmp_path, "010101", {"proposals": [{"id": "p1", "binds": 5}]})
    assert arm(tmp_path) == []


def test_a_bare_list_document_is_read(tmp_path):
    _write(tmp_path, "010101", [{"id": "p1", "breaks": "3"}])
    assert len(arm(tmp_path)) == 1


def test_a_bare_list_with_a_count_is_quiet(tmp_path):
    _write(tmp_path, "010101", [{"id": "p1", "breaks": 3}])
    assert arm(tmp_path) == []


def test_an_entry_without_an_id_is_named_by_position(tmp_path):
    _write(tmp_path, "010101", {"proposals": [{"binds": 1}, {"breaks": "2"}]})
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "#2" in problems[0]


def test_a_scalar_entry_is_skipped(tmp_path):
    _write(tmp_path, "010101", {"proposals": ["nope", {"id": "p1", "breaks": 1}]})
    assert arm(tmp_path) == []


def test_a_document_without_a_list_is_skipped(tmp_path):
    _write(tmp_path, "010101", {"proposals": {"id": "p1"}})
    assert arm(tmp_path) == []


def test_an_unreadable_file_is_skipped(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "010101"
    gates.mkdir(parents=True)
    (gates / "proposals.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_two_bad_proposals_are_two_problems(tmp_path):
    _write(tmp_path, "010101", {"proposals": [{"id": "p1", "breaks": -1}, {"id": "p2", "breaks": "x"}]})
    assert len(arm(tmp_path)) == 2


def test_a_good_proposal_beside_a_bad_one_reports_only_the_bad(tmp_path):
    _write(tmp_path, "010101", {"proposals": [{"id": "p1", "breaks": 0}, {"id": "p2", "breaks": "x"}]})
    problems = arm(tmp_path)
    assert len(problems) == 1 and "p2" in problems[0]


def test_the_real_tree_is_silent():
    root = Path(__file__).resolve().parents[1]
    assert arm(root) == []
