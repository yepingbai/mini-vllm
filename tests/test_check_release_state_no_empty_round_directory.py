"""Tests for the empty-round-directory arm."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _no_empty_round_directory_unbound as arm  # noqa: E402


def _round(root: Path, run: str) -> Path:
    d = root / "benchmarks" / "results" / "gates" / run
    d.mkdir(parents=True, exist_ok=True)
    return d


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_round_with_a_record_is_silent(tmp_path: Path) -> None:
    d = _round(tmp_path, "220806")
    (d / "no_gate.json").write_text("{}", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_empty_round_is_reported(tmp_path: Path) -> None:
    _round(tmp_path, "220806")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "220806" in rows[0]


def test_a_round_with_only_a_subdirectory_is_not_empty(tmp_path: Path) -> None:
    d = _round(tmp_path, "220806")
    (d / "raw").mkdir()
    assert arm(tmp_path) == []


def test_a_plain_file_in_gates_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    (gates / "README.md").write_text("x", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_empty_directory_that_is_not_a_round_name_is_still_reported(tmp_path: Path) -> None:
    _round(tmp_path, "draft")
    assert len(arm(tmp_path)) == 1


def test_each_empty_round_is_reported_separately(tmp_path: Path) -> None:
    _round(tmp_path, "220806")
    _round(tmp_path, "220807")
    rows = arm(tmp_path)
    assert len(rows) == 2
    assert any("220806" in row for row in rows)
    assert any("220807" in row for row in rows)


def test_a_filled_round_does_not_hide_an_empty_one(tmp_path: Path) -> None:
    filled = _round(tmp_path, "220806")
    (filled / "gate.json").write_text("{}", encoding="utf-8")
    _round(tmp_path, "220807")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "220807" in rows[0]


def test_the_message_names_the_directory(tmp_path: Path) -> None:
    _round(tmp_path, "220806")
    assert "gates/220806" in arm(tmp_path)[0]


def test_a_deeply_nested_file_counts_as_a_record(tmp_path: Path) -> None:
    d = _round(tmp_path, "220806")
    (d / "raw").mkdir()
    (d / "raw" / "round0.jsonl").write_text("{}", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_empty_gates_root_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results" / "gates").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_missing_benchmarks_tree_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_two_empty_rounds_report_two_rows(tmp_path: Path) -> None:
    _round(tmp_path, "220806").rmdir
    _round(tmp_path, "220806")
    _round(tmp_path, "220807")
    assert len(arm(tmp_path)) == 2


def test_a_hidden_file_counts(tmp_path: Path) -> None:
    d = _round(tmp_path, "220806")
    (d / ".keep").write_text("", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_no_empty_round_directory_unbound(root)" in text
    assert "bad_no_empty_round_directory" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a round directory the archive names holds no record" in text
