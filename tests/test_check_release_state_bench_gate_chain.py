"""Arm 596: a proof's bench-gate unchanged-since chain ends at its own round."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

CHECKER = Path(__file__).resolve().parents[1] / "scripts/check_release_state.py"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location("checker_under_test", CHECKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def arm(checked):
    return checked._a_bench_gate_unchanged_chain_ends_at_its_own_round_unbound


def _record(tmp_path: Path, line, run="000003", held=("000001", "000002")):
    for name in held:
        (tmp_path / "benchmarks/results/gates" / name).mkdir(parents=True, exist_ok=True)
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "timed_path_proof.json").write_text(
        json.dumps({"timed_path_check": {"bench_gate_unchanged_since": line}}), encoding="utf-8"
    )
    return tmp_path


def test_a_chain_ending_at_its_own_round_passes(arm, tmp_path):
    root = _record(tmp_path, "identical 000001 -> 000002 -> 000003")
    assert arm(root) == []


def test_a_single_link_chain_passes(arm, tmp_path):
    assert arm(_record(tmp_path, "identical 000003")) == []


def test_the_prose_around_the_chain_does_not_matter(arm, tmp_path):
    root = _record(tmp_path, "v011 candidate (cycle 000001); identical 000001 -> 000003")
    assert arm(root) == []


def test_a_chain_naming_an_absent_round_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, "identical 000001 -> 099999 -> 000003"))
    assert len(bad) == 1 and "nothing can open" in bad[0]


def test_the_break_names_the_absent_round(arm, tmp_path):
    assert "099999" in arm(_record(tmp_path, "identical 000001 -> 099999 -> 000003"))[0]


def test_a_chain_ending_elsewhere_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, "identical 000001 -> 000002"))
    assert len(bad) == 1 and "not at this record's own run" in bad[0]


def test_a_chain_with_no_cycle_id_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, "identical since forever"))
    assert len(bad) == 1 and "cites no cycle" in bad[0]


def test_the_break_names_the_run_and_file(arm, tmp_path):
    root = _record(tmp_path, "identical 000001 -> 000002")
    assert "gates/000003/timed_path_proof.json" in arm(root)[0]


def test_an_absent_round_and_a_short_chain_are_both_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, "identical 099999 -> 000002"))
    assert len(bad) == 2


def test_every_record_is_judged_against_its_own_run(arm, tmp_path):
    _record(tmp_path, "identical 000001 -> 000003", run="000003")
    root = _record(tmp_path, "identical 000001 -> 000004", run="000004", held=("000001", "000002", "000003"))
    assert arm(root) == []


def test_a_proof_without_the_line_is_not_judged(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000003"
    gate.mkdir(parents=True)
    (gate / "timed_path_proof.json").write_text(json.dumps({"timed_path_check": {}}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_check_that_is_not_an_object_is_not_judged(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000003"
    gate.mkdir(parents=True)
    (gate / "timed_path_proof.json").write_text(json.dumps({"timed_path_check": []}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_value_that_is_not_a_string_is_not_judged(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000003"
    gate.mkdir(parents=True)
    (gate / "timed_path_proof.json").write_text(
        json.dumps({"timed_path_check": {"bench_gate_unchanged_since": 1}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_body_that_is_not_an_object_is_not_judged(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000003"
    gate.mkdir(parents=True)
    (gate / "timed_path_proof.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_tree_without_gates_reports_nothing(arm, tmp_path):
    assert arm(tmp_path) == []


def test_a_clean_record_beside_a_breaking_one_is_not_reported(arm, tmp_path):
    good = tmp_path / "benchmarks/results/gates/000009"
    good.mkdir(parents=True)
    (good / "timed_path_proof.json").write_text(
        json.dumps({"timed_path_check": {"bench_gate_unchanged_since": "identical 000009"}}), encoding="utf-8"
    )
    root = _record(tmp_path, "identical 000001 -> 000002")
    bad = arm(root)
    assert len(bad) == 1 and "gates/000003/" in bad[0]


def test_five_digit_numbers_are_not_cycles(arm, tmp_path):
    root = _record(tmp_path, "identical 00001 -> 000003")
    assert arm(root) == []


def test_the_arm_reads_the_real_tree_clean(arm):
    assert arm(Path(__file__).resolve().parents[1]) == []
