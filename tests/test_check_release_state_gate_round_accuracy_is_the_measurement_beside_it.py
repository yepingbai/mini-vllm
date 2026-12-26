"""Tests for the gate-accuracy-is-the-measurement arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _gate_round_accuracy_is_the_measurement_beside_it_unbound as arm  # noqa: E402


def _round(root: Path, name: str, verdict=None, measured=None) -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    if verdict is not None:
        (folder / "gate.json").write_text(json.dumps(verdict), encoding="utf-8")
    if measured is not None:
        (folder / "comparison.json").write_text(json.dumps(measured), encoding="utf-8")


def _blocks(**overrides):
    return {"accuracy": dict({"passed": True, "exact": 12, "total": 12}, **overrides)}


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_matching_accuracy_square_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "071859", _blocks(), _blocks())
    assert arm(tmp_path) == []


def test_a_failing_round_that_agrees_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "071859",
           _blocks(passed=False, exact=11),
           _blocks(passed=False, exact=11))
    assert arm(tmp_path) == []


def test_a_different_exact_count_is_reported(tmp_path: Path) -> None:
    _round(tmp_path, "071859", _blocks(), _blocks(exact=11))
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "accuracy.exact=12" in bad[0]
    assert "not the one the measurement produced" in bad[0]


def test_a_different_pass_flag_is_reported(tmp_path: Path) -> None:
    _round(tmp_path, "071859", _blocks(passed=True), _blocks(passed=False))
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "accuracy.passed=True" in bad[0]


def test_a_different_total_is_reported(tmp_path: Path) -> None:
    _round(tmp_path, "071859", _blocks(total=12), _blocks(total=13))
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "accuracy.total=12" in bad[0]


def test_three_disagreements_are_all_reported(tmp_path: Path) -> None:
    _round(tmp_path, "071859",
           _blocks(passed=True, exact=12, total=12),
           _blocks(passed=False, exact=11, total=13))
    assert len(arm(tmp_path)) == 3


def test_a_gate_round_without_a_comparison_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "071859", _blocks())
    assert arm(tmp_path) == []


def test_a_gate_round_without_an_accuracy_block_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "071859", {"passed": True}, _blocks())
    assert arm(tmp_path) == []


def test_a_measurement_without_an_accuracy_block_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "071859", _blocks(), {"passed": True})
    assert arm(tmp_path) == []


def test_a_field_the_verdict_does_not_state_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "071859", {"accuracy": {"passed": True}}, _blocks())
    assert arm(tmp_path) == []


def test_a_no_gate_round_is_not_judged(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "071859"
    folder.mkdir(parents=True)
    (folder / "no_gate.json").write_text(json.dumps({"kind": "no_gate", "accuracy": {}}),
                                         encoding="utf-8")
    (folder / "comparison.json").write_text(json.dumps(_blocks()), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_verdict_that_is_not_an_object_is_ignored(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "071859"
    folder.mkdir(parents=True)
    (folder / "gate.json").write_text("[]", encoding="utf-8")
    (folder / "comparison.json").write_text(json.dumps(_blocks()), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_measurement_is_ignored(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "071859"
    folder.mkdir(parents=True)
    (folder / "gate.json").write_text(json.dumps(_blocks()), encoding="utf-8")
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_round_accuracy_is_the_measurement_beside_it_unbound(root)" in text
    assert "bad_gate_round_accuracy_is_the_measurement_beside_it" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate round's accuracy is not the measurement beside it" in text
