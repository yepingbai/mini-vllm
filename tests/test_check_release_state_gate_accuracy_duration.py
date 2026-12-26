"""Tests for the gate accuracy-duration arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _gate_accuracy_duration_unbound as arm  # noqa: E402


def _gate(root: Path, run: str, total=190.0, certified=11.5) -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    document: dict = {"run_id": run}
    if total is not None:
        document["duration_s"] = total
    if certified is not None:
        document["accuracy"] = {"duration_s": certified}
    (gate / "comparison.json").write_text(json.dumps(document), encoding="utf-8")


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_accuracy_pass_fitting_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "174108")
    assert arm(tmp_path) == []


def test_an_equal_pair_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "174108", total=11.5, certified=11.5)
    assert arm(tmp_path) == []


def test_a_longer_accuracy_pass_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "174108", total=10.0, certified=240.0)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/174108/comparison.json" in rows[0]
    assert "240.0" in rows[0] and "10.0" in rows[0]


def test_integer_durations_are_read(tmp_path: Path) -> None:
    _gate(tmp_path, "174108", total=10, certified=11)
    assert len(arm(tmp_path)) == 1


def test_an_absent_total_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "174108", total=None, certified=240.0)
    assert arm(tmp_path) == []


def test_an_absent_accuracy_block_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "174108", certified=None)
    assert arm(tmp_path) == []


def test_an_absent_accuracy_duration_is_silent(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "174108"
    _gate(tmp_path, "174108", certified=None)
    document = json.loads((gate / "comparison.json").read_text(encoding="utf-8"))
    document["accuracy"] = {"exact": 12}
    (gate / "comparison.json").write_text(json.dumps(document), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_string_duration_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "174108", total="190", certified=240.0)
    assert arm(tmp_path) == []


def test_a_boolean_is_not_a_duration(tmp_path: Path) -> None:
    _gate(tmp_path, "174108", total=True, certified=240.0)
    assert arm(tmp_path) == []


def test_a_non_object_accuracy_block_is_silent(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "174108"
    _gate(tmp_path, "174108")
    document = json.loads((gate / "comparison.json").read_text(encoding="utf-8"))
    document["accuracy"] = None
    (gate / "comparison.json").write_text(json.dumps(document), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_fractional_overflow_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "174108", total=10.0, certified=10.5)
    assert len(arm(tmp_path)) == 1


def test_one_bad_gate_does_not_hide_another(tmp_path: Path) -> None:
    _gate(tmp_path, "174108", total=10.0, certified=240.0)
    _gate(tmp_path, "175000")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "174108" in rows[0]
