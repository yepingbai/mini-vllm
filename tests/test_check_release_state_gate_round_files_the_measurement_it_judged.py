"""Tests for the gate-round-files-its-measurement arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _gate_round_files_the_measurement_it_judged_unbound as arm  # noqa: E402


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


def test_a_measured_gate_round_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "052143", "gate.json", "comparison.json")
    assert arm(tmp_path) == []


def test_a_no_gate_round_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "052143", "no_gate.json")
    assert arm(tmp_path) == []


def test_a_comparison_alone_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "052143", "comparison.json")
    assert arm(tmp_path) == []


def test_an_empty_round_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results" / "gates" / "052143").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_gate_round_without_a_measurement_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "052143", "gate.json")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "052143" in bad[0]
    assert "comparison.json" in bad[0]


def test_one_bare_verdict_among_measured_rounds_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "052143", "gate.json", "comparison.json")
    _gate(tmp_path, "052144", "no_gate.json")
    _gate(tmp_path, "052145", "gate.json")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "gates/052145/" in bad[0]


def test_two_bare_verdicts_are_both_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "052143", "gate.json")
    _gate(tmp_path, "052144", "gate.json")
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert [b.split("/")[1] for b in bad] == ["052143", "052144"]


def test_a_measurement_that_is_only_a_directory_is_reported(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "052143"
    (folder / "comparison.json").mkdir(parents=True)
    (folder / "gate.json").write_text("{}", encoding="utf-8")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "052143" in bad[0]


def test_a_plain_file_in_the_gates_directory_is_ignored(tmp_path: Path) -> None:
    _gate(tmp_path, "052143", "gate.json", "comparison.json")
    (tmp_path / "benchmarks" / "results" / "gates" / "notes.txt").write_text("x", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_round_files_the_measurement_it_judged_unbound(root)" in text
    assert "bad_gate_round_files_the_measurement_it_judged" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate round files no measurement" in text
