"""Tests for the gate-pass-cannot-be-measured-on-a-dirty-tree arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_pass_cannot_be_measured_on_a_dirty_tree_unbound as arm,
)


def _write(root: Path, candidate: object, passed: object = None, name: str = "233326") -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "comparison.json").write_text(
        json.dumps({"candidate": candidate, "passed": passed}), encoding="utf-8"
    )


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_clean_pass_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"dirty": False}, passed=True)
    assert arm(tmp_path) == []


def test_a_dirty_rejection_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"dirty": True}, passed=False)
    assert arm(tmp_path) == []


def test_a_dirty_pass_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"dirty": True}, passed=True)
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "233326" in bad[0]


def test_a_missing_verdict_beside_a_dirty_tree_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"dirty": True})
    assert arm(tmp_path) == []


def test_a_verdict_that_is_not_a_boolean_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"dirty": True}, passed="true")
    assert arm(tmp_path) == []


def test_a_missing_dirty_field_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"sha": "abc"}, passed=True)
    assert arm(tmp_path) == []


def test_a_candidate_that_is_not_a_mapping_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, ["dirty"], passed=True)
    assert arm(tmp_path) == []


def test_no_candidate_block_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "233326"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({"passed": True}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_string_dirty_flag_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"dirty": "false"}, passed=True)
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "not a yes or no" in bad[0]


def test_a_numeric_dirty_flag_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"dirty": 0}, passed=False)
    assert len(arm(tmp_path)) == 1


def test_a_null_dirty_flag_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"dirty": None}, passed=True)
    assert arm(tmp_path) == []


def test_a_clean_rejection_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"dirty": False}, passed=False)
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "233326"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "233326"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps([1]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_pass_cannot_be_measured_on_a_dirty_tree_unbound(root)" in text
    assert "bad_gate_pass_cannot_be_measured_on_a_dirty_tree" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate certifies a pass over a dirty candidate worktree" in text
