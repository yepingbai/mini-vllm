"""Tests for the receipt file-count arm: the quote is the cited suite's size."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._a_receipt_quotes_the_suite_size_it_cites_unbound


def write_round(root: Path, run_id: str, quoted: object, held: object, name: str = "no_gate.json") -> None:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "pytest.json").write_text(json.dumps({"files": held}), encoding="utf-8")
    (gates / name).write_text(
        json.dumps({"test_suite": {"artifact": f"benchmarks/results/gates/{run_id}/pytest.json", "files": quoted}}),
        encoding="utf-8",
    )


def test_an_agreeing_quote_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "064322", 585, 585)
    assert arm(tmp_path) == []


def test_an_understated_quote_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "064322", 580, 586)
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "064322" in bad[0]
    assert "580" in bad[0]
    assert "586" in bad[0]


def test_an_overstated_quote_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "064322", 587, 586)
    assert len(arm(tmp_path)) == 1


def test_a_gate_receipt_is_read_too(tmp_path: Path) -> None:
    write_round(tmp_path, "064322", 1, 2, name="gate.json")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "gate.json" in bad[0]


def test_a_missing_quote_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "064322", None, 586)
    assert arm(tmp_path) == []


def test_a_missing_held_count_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "064322", 586, None)
    assert arm(tmp_path) == []


def test_a_boolean_quote_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "064322", True, 586)
    assert arm(tmp_path) == []


def test_a_boolean_held_count_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "064322", 586, True)
    assert arm(tmp_path) == []


def test_a_missing_citation_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "064322"
    gates.mkdir(parents=True)
    (gates / "no_gate.json").write_text(json.dumps({"test_suite": {"files": 5}}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_citation_to_no_file_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "064322"
    gates.mkdir(parents=True)
    (gates / "no_gate.json").write_text(
        json.dumps({"test_suite": {"artifact": "benchmarks/results/gates/064322/absent.json", "files": 5}}),
        encoding="utf-8",
    )
    assert arm(tmp_path) == []


def test_a_receipt_without_a_test_suite_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "064322"
    gates.mkdir(parents=True)
    (gates / "no_gate.json").write_text(json.dumps({"files": 5}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_object_receipt_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "064322"
    gates.mkdir(parents=True)
    (gates / "no_gate.json").write_text("[1]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_object_held_suite_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "064322"
    gates.mkdir(parents=True)
    (gates / "pytest.json").write_text("[1]", encoding="utf-8")
    (gates / "no_gate.json").write_text(
        json.dumps({"test_suite": {"artifact": "benchmarks/results/gates/064322/pytest.json", "files": 5}}),
        encoding="utf-8",
    )
    assert arm(tmp_path) == []


def test_a_missing_gates_tree_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_every_receipt_is_read(tmp_path: Path) -> None:
    write_round(tmp_path, "064322", 5, 5)
    write_round(tmp_path, "060945", 6, 6)
    assert arm(tmp_path) == []


def test_a_bad_receipt_beside_a_good_one_is_reported_once(tmp_path: Path) -> None:
    write_round(tmp_path, "064322", 5, 5)
    write_round(tmp_path, "060945", 6, 7)
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "060945" in bad[0]


def test_a_relative_citation_resolves_beside_the_receipt(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "064322"
    gates.mkdir(parents=True)
    (gates / "pytest.json").write_text(json.dumps({"files": 4}), encoding="utf-8")
    (gates / "no_gate.json").write_text(
        json.dumps({"test_suite": {"artifact": "pytest.json", "files": 4}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_the_arm_is_wired_into_the_report(tmp_path: Path) -> None:
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    wire = "    bad_a_receipt_quotes_the_suite_size_it_cites = _a_receipt_quotes_the_suite_size_it_cites_unbound(root)\n"
    assert source.count(wire) == 1
    assert (
        "not bad_a_receipt_quotes_the_suite_size_it_cites, "
        '"a receipt quotes a file count its cited suite does not hold'
    ) in source
