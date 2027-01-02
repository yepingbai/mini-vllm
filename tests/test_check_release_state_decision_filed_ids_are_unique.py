"""Tests for the decision filed-ids uniqueness arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _decision_filed_ids_are_unique_unbound as arm  # noqa: E402


def _decision(root: Path, run: str, payload) -> None:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "proposals_decision.json").write_text(json.dumps(payload), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_decision_without_filed_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "135001-r5", {"lane_count": 2})
    assert arm(tmp_path) == []


def test_an_empty_filed_list_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "135001-r5", {"filed": []})
    assert arm(tmp_path) == []


def test_one_id_is_silent(tmp_path: Path) -> None:
    _decision(tmp_path, "135001-r5", {"filed": ["135001-r5-p1"]})
    assert arm(tmp_path) == []


def test_three_distinct_ids_are_silent(tmp_path: Path) -> None:
    _decision(tmp_path, "135001-r5",
              {"filed": ["135001-r5-p1", "135001-r5-p2", "135001-r5-p3"]})
    assert arm(tmp_path) == []


def test_a_repeated_id_is_one_finding(tmp_path: Path) -> None:
    _decision(tmp_path, "135001-r5", {"filed": ["135001-r5-p1", "135001-r5-p1"]})
    bad = arm(tmp_path)
    assert len(bad) == 1 and "135001-r5-p1" in bad[0]


def test_a_triple_repeat_names_the_id_once(tmp_path: Path) -> None:
    _decision(tmp_path, "135001-r5", {"filed": ["135001-r5-p1"] * 3})
    bad = arm(tmp_path)
    assert len(bad) == 1 and bad[0].count("135001-r5-p1") == 1


def test_two_repeats_are_named_together(tmp_path: Path) -> None:
    _decision(tmp_path, "135001-r5",
              {"filed": ["a", "b", "a", "b"]})
    bad = arm(tmp_path)
    assert len(bad) == 1 and "a" in bad[0] and "b" in bad[0]


def test_entries_that_are_not_strings_are_not_counted(tmp_path: Path) -> None:
    _decision(tmp_path, "135001-r5", {"filed": ["135001-r5-p1", 3, None]})
    assert arm(tmp_path) == []


def test_a_blank_entry_does_not_repeat_an_id(tmp_path: Path) -> None:
    _decision(tmp_path, "135001-r5", {"filed": ["  ", "135001-r5-p1", "  "]})
    assert arm(tmp_path) == []


def test_a_filed_that_is_not_a_list_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "135001-r5", {"filed": "135001-r5-p1"})
    assert arm(tmp_path) == []


def test_one_contradiction_among_agreeing_decisions_is_one_finding(tmp_path: Path) -> None:
    _decision(tmp_path, "135001-r5", {"filed": ["a", "b"]})
    _decision(tmp_path, "135002", {"filed": ["c", "c"]})
    _decision(tmp_path, "135003", {"filed": ["d"]})
    assert len(arm(tmp_path)) == 1


def test_a_list_shaped_document_is_refused_by_the_reader(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "135001-r5"
    folder.mkdir(parents=True)
    (folder / "proposals_decision.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_decision_filed_ids_are_unique_unbound(root)" in text
    assert "bad_decision_filed_ids_are_unique" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a decision files the same proposal id more than once" in text
