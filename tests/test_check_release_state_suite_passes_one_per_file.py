"""Tests for the slice-coverage arm: a slice passes at least one test per file."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._every_suite_file_contributes_a_passing_test_unbound


def write_round(root: Path, run_id: str, passed: object, files: object, name: str = "no_gate.json") -> None:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    (gates / name).write_text(
        json.dumps({"test_suite": {"passed": passed, "files": files}}), encoding="utf-8"
    )


def test_more_passes_than_files_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "092052", 9102, 591)
    assert arm(tmp_path) == []


def test_one_pass_per_file_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "092052", 591, 591)
    assert arm(tmp_path) == []


def test_fewer_passes_than_files_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "092052", 12, 591)
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "092052" in bad[0]
    assert "591" in bad[0]
    assert "12" in bad[0]


def test_a_gate_receipt_is_read_too(tmp_path: Path) -> None:
    write_round(tmp_path, "092052", 1, 2, name="gate.json")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "gate.json" in bad[0]


def test_a_missing_passed_count_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "092052", None, 591)
    assert arm(tmp_path) == []


def test_a_missing_file_count_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "092052", 12, None)
    assert arm(tmp_path) == []


def test_a_boolean_passed_count_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "092052", True, 591)
    assert arm(tmp_path) == []


def test_a_boolean_file_count_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "092052", 12, False)
    assert arm(tmp_path) == []


def test_a_receipt_without_a_test_suite_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "092052"
    gates.mkdir(parents=True)
    (gates / "no_gate.json").write_text(json.dumps({"files": 5}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_object_test_suite_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "092052"
    gates.mkdir(parents=True)
    (gates / "no_gate.json").write_text(json.dumps({"test_suite": [1]}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_object_receipt_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "092052"
    gates.mkdir(parents=True)
    (gates / "no_gate.json").write_text("[1]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_gates_tree_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_zero_passes_over_zero_files_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "092052", 0, 0)
    assert arm(tmp_path) == []


def test_one_pass_over_zero_files_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "092052", 1, 0)
    assert arm(tmp_path) == []


def test_zero_passes_over_one_file_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "092052", 0, 1)
    assert len(arm(tmp_path)) == 1


def test_every_receipt_is_read(tmp_path: Path) -> None:
    write_round(tmp_path, "092052", 9102, 591)
    write_round(tmp_path, "084025", 9094, 590)
    assert arm(tmp_path) == []


def test_a_bad_receipt_beside_a_good_one_is_reported_once(tmp_path: Path) -> None:
    write_round(tmp_path, "092052", 9102, 591)
    write_round(tmp_path, "084025", 3, 590)
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "084025" in bad[0]


def test_the_arm_is_wired_into_the_report(tmp_path: Path) -> None:
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    wire = "    bad_every_suite_file_contributes_a_passing_test = _every_suite_file_contributes_a_passing_test_unbound(root)\n"
    assert source.count(wire) == 1
    assert (
        "not bad_every_suite_file_contributes_a_passing_test, "
        '"a receipt counts more test files than tests it passed'
    ) in source
