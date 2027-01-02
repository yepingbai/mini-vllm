"""Tests for the no-gate-round-files-no-measurement arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _no_gate_round_files_no_measurement_unbound as arm  # noqa: E402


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


def test_a_no_gate_round_alone_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "050503", "no_gate.json")
    assert arm(tmp_path) == []


def test_a_measured_gate_round_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "050503", "gate.json", "comparison.json")
    assert arm(tmp_path) == []


def test_a_comparison_without_a_verdict_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "050503", "comparison.json")
    assert arm(tmp_path) == []


def test_an_empty_round_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results" / "gates" / "050503").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_no_gate_round_with_a_measurement_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "050503", "no_gate.json", "comparison.json")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "050503" in bad[0]
    assert "no_gate.json" in bad[0]
    assert "comparison.json" in bad[0]


def test_one_claiming_round_among_honest_ones_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "050503", "no_gate.json")
    _gate(tmp_path, "050504", "gate.json", "comparison.json")
    _gate(tmp_path, "050505", "no_gate.json", "comparison.json")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "gates/050505/" in bad[0]


def test_three_claiming_rounds_are_all_reported(tmp_path: Path) -> None:
    for run in ("050503", "050504", "050505"):
        _gate(tmp_path, run, "no_gate.json", "comparison.json")
    bad = arm(tmp_path)
    assert len(bad) == 3
    assert [b.split("/")[1] for b in bad] == ["050503", "050504", "050505"]


def test_a_measurement_that_is_a_directory_is_not_counted(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "050503"
    (folder / "comparison.json").mkdir(parents=True)
    (folder / "no_gate.json").write_text("{}", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_plain_file_in_the_gates_directory_is_ignored(tmp_path: Path) -> None:
    _gate(tmp_path, "050503", "no_gate.json")
    (tmp_path / "benchmarks" / "results" / "gates" / "notes.txt").write_text("x", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_no_gate_round_files_no_measurement_unbound(root)" in text
    assert "bad_no_gate_round_files_no_measurement" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a round that claims no gate carries a measurement" in text
