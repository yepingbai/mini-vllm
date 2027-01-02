"""Tests for the gate-verdict-is-the-measurement arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _gate_round_verdict_is_the_measurement_beside_it_unbound as arm  # noqa: E402


def _round(root: Path, name: str, verdict=None, measured=None) -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    if verdict is not None:
        (folder / "gate.json").write_text(json.dumps(verdict), encoding="utf-8")
    if measured is not None:
        (folder / "comparison.json").write_text(json.dumps(measured), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_matching_verdict_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "070149", {"perf_index": 1.052, "passed": True},
           {"perf_index": 1.052, "passed": True})
    assert arm(tmp_path) == []


def test_a_rejected_round_that_agrees_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "070149", {"perf_index": 0.98, "passed": False},
           {"perf_index": 0.98, "passed": False})
    assert arm(tmp_path) == []


def test_an_index_rounded_to_six_decimals_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "045005", {"perf_index": 0.994729},
           {"perf_index": 0.9947289307976362})
    assert arm(tmp_path) == []


def test_an_index_the_measurement_contradicts_is_reported(tmp_path: Path) -> None:
    _round(tmp_path, "070149", {"perf_index": 1.05, "passed": True},
           {"perf_index": 1.01, "passed": True})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "perf_index=1.05" in bad[0]
    assert "judged a number it did not measure" in bad[0]


def test_a_passed_flag_the_measurement_contradicts_is_reported(tmp_path: Path) -> None:
    _round(tmp_path, "070149", {"perf_index": 1.05, "passed": True},
           {"perf_index": 1.05, "passed": False})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "passed=True" in bad[0]
    assert "not the one the measurement produced" in bad[0]


def test_both_disagreements_are_reported(tmp_path: Path) -> None:
    _round(tmp_path, "070149", {"perf_index": 1.05, "passed": True},
           {"perf_index": 1.01, "passed": False})
    assert len(arm(tmp_path)) == 2


def test_a_verdict_without_a_comparison_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "070149", {"perf_index": 1.05, "passed": True})
    assert arm(tmp_path) == []


def test_a_comparison_without_a_perf_index_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "070149", {"perf_index": 1.05}, {"passed": True})
    assert arm(tmp_path) == []


def test_a_verdict_without_a_numeric_perf_index_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "070149", {"perf_index": None, "passed": True},
           {"perf_index": 1.02, "passed": True})
    assert arm(tmp_path) == []


def test_a_no_gate_round_is_not_judged(tmp_path: Path) -> None:
    _round(tmp_path, "070149", None, {"perf_index": 1.02, "passed": False})
    (tmp_path / "benchmarks" / "results" / "gates" / "070149" / "no_gate.json").write_text(
        json.dumps({"kind": "no_gate", "passed": False}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_verdict_that_is_not_an_object_is_ignored(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "070149"
    folder.mkdir(parents=True)
    (folder / "gate.json").write_text("[]", encoding="utf-8")
    (folder / "comparison.json").write_text(json.dumps({"perf_index": 1.02}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_comparison_is_ignored(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "070149"
    folder.mkdir(parents=True)
    (folder / "gate.json").write_text(json.dumps({"perf_index": 1.02}), encoding="utf-8")
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_plain_file_where_a_round_belongs_is_ignored(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates"
    folder.mkdir(parents=True)
    (folder / "070149").write_text("x", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_round_verdict_is_the_measurement_beside_it_unbound(root)" in text
    assert "bad_gate_round_verdict_is_the_measurement_beside_it" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate round's verdict is not the measurement beside it" in text
