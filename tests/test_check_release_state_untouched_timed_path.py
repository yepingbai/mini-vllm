"""A round that left the timed path untouched cannot file a measurement of it."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_untouched_timed_path_carries_no_measurement_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


def _round(root: Path, run: str, receipt_name: str, receipt, proof) -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / receipt_name).write_text(json.dumps(receipt), encoding="utf-8")
    (gate / "timed_path_proof.json").write_text(json.dumps(proof), encoding="utf-8")
    return root


def _no_gate(untouched=True):
    return {"run_id": "130000", "kind": "no_gate", "timed_path_untouched": untouched}


def test_an_untouched_claim_beside_a_reused_figure_is_green(checked, tmp_path):
    _round(tmp_path, "130000", "no_gate.json", _no_gate(), {"measured": False})
    assert checked._untouched_timed_path_carries_no_measurement_unbound(tmp_path) == []


def test_an_untouched_claim_beside_a_measurement_is_reported(checked, tmp_path):
    _round(tmp_path, "130000", "no_gate.json", _no_gate(), {"measured": True})
    findings = checked._untouched_timed_path_carries_no_measurement_unbound(tmp_path)
    assert len(findings) == 1
    assert "130000" in findings[0] and "timed_path_untouched" in findings[0]


def test_a_measured_round_may_file_a_measurement(checked, tmp_path):
    _round(tmp_path, "130000", "gate.json", {"timed_path_untouched": False}, {"measured": True})
    assert checked._untouched_timed_path_carries_no_measurement_unbound(tmp_path) == []


def test_a_receipt_without_the_flag_is_not_judged(checked, tmp_path):
    _round(tmp_path, "130000", "no_gate.json", {"kind": "no_gate"}, {"measured": True})
    assert checked._untouched_timed_path_carries_no_measurement_unbound(tmp_path) == []


def test_a_false_flag_is_not_an_untouched_claim(checked, tmp_path):
    _round(
        tmp_path, "130000", "no_gate.json", _no_gate(untouched=False), {"measured": True}
    )
    assert checked._untouched_timed_path_carries_no_measurement_unbound(tmp_path) == []


def test_a_proof_without_the_flag_is_not_judged(checked, tmp_path):
    _round(tmp_path, "130000", "no_gate.json", _no_gate(), {"b8_tok_s": 78.76})
    assert checked._untouched_timed_path_carries_no_measurement_unbound(tmp_path) == []


def test_a_non_boolean_measurement_is_not_judged(checked, tmp_path):
    _round(tmp_path, "130000", "no_gate.json", _no_gate(), {"measured": "yes"})
    assert checked._untouched_timed_path_carries_no_measurement_unbound(tmp_path) == []


def test_a_zero_measurement_is_not_a_measurement(checked, tmp_path):
    _round(tmp_path, "130000", "no_gate.json", _no_gate(), {"measured": 1})
    assert checked._untouched_timed_path_carries_no_measurement_unbound(tmp_path) == []


def test_a_directory_without_a_receipt_is_not_judged(checked, tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "130000"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "timed_path_proof.json").write_text('{"measured": true}', encoding="utf-8")
    assert checked._untouched_timed_path_carries_no_measurement_unbound(tmp_path) == []


def test_a_directory_without_a_proof_is_not_judged(checked, tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "130000"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "no_gate.json").write_text(json.dumps(_no_gate()), encoding="utf-8")
    assert checked._untouched_timed_path_carries_no_measurement_unbound(tmp_path) == []


def test_a_proof_that_will_not_parse_is_not_judged(checked, tmp_path):
    _round(tmp_path, "130000", "no_gate.json", _no_gate(), {})
    gate = tmp_path / "benchmarks" / "results" / "gates" / "130000"
    (gate / "timed_path_proof.json").write_text("{not json", encoding="utf-8")
    assert checked._untouched_timed_path_carries_no_measurement_unbound(tmp_path) == []


def test_two_rounds_are_judged_on_their_own(checked, tmp_path):
    _round(tmp_path, "130000", "no_gate.json", _no_gate(), {"measured": False})
    _round(tmp_path, "140000", "no_gate.json", _no_gate(), {"measured": True})
    findings = checked._untouched_timed_path_carries_no_measurement_unbound(tmp_path)
    assert len(findings) == 1 and "140000" in findings[0]


def test_the_real_archive_still_passes(checked):
    assert checked._untouched_timed_path_carries_no_measurement_unbound(ROOT) == []
