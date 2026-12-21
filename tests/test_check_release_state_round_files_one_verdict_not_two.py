"""Tests for the round-files-one-verdict arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _round_files_one_verdict_not_two_unbound as arm  # noqa: E402


def _gate(root: Path, run: str, *names: str) -> None:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / name).write_text(json.dumps({"kind": name}), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_no_gate_round_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "044807", "no_gate.json")
    assert arm(tmp_path) == []


def test_a_gate_round_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "044807", "gate.json")
    assert arm(tmp_path) == []


def test_a_round_with_comparison_only_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "044807", "comparison.json")
    assert arm(tmp_path) == []


def test_an_empty_round_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results" / "gates" / "044807").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_round_filing_both_verdicts_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "044807", "no_gate.json", "gate.json")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "044807" in bad[0]
    assert "no_gate.json" in bad[0]
    assert "gate.json" in bad[0]


def test_both_verdicts_beside_a_comparison_are_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "044807", "no_gate.json", "gate.json", "comparison.json")
    assert len(arm(tmp_path)) == 1


def test_one_double_verdict_among_good_rounds_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "044807", "no_gate.json")
    _gate(tmp_path, "044808", "gate.json")
    _gate(tmp_path, "044809", "no_gate.json", "gate.json")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "gates/044809/" in bad[0]


def test_a_verdict_that_is_a_directory_is_not_counted(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "044807"
    (folder / "no_gate.json").mkdir(parents=True)
    (folder / "gate.json").write_text("{}", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_plain_file_in_the_gates_directory_is_ignored(tmp_path: Path) -> None:
    _gate(tmp_path, "044807", "no_gate.json")
    (tmp_path / "benchmarks" / "results" / "gates" / "notes.txt").write_text("x", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_round_files_one_verdict_not_two_unbound(root)" in text
    assert "bad_round_files_one_verdict_not_two" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a round files two verdicts" in text
