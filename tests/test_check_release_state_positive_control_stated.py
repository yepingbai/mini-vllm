"""Arm 591: a stated positive control is a non-empty string."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

CHECKER = Path(__file__).resolve().parents[1] / "scripts/check_release_state.py"


@pytest.fixture(scope="module")
def arm():
    spec = importlib.util.spec_from_file_location("checker_under_test", CHECKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._a_positive_control_is_stated_not_assumed_unbound


def _tree(tmp_path: Path, record=None, raw=None) -> Path:
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "no_gate.json").write_text(
        raw if raw is not None else json.dumps(record), encoding="utf-8"
    )
    return tmp_path


def _ev(text) -> dict:
    return {"correctness_evidence": {"positive_control": text}}


def test_a_stated_control_passes(arm, tmp_path):
    assert arm(_tree(tmp_path, _ev("052002 is the control that moves the counter"))) == []


def test_a_case_id_style_control_passes(arm, tmp_path):
    assert arm(_tree(tmp_path, _ev("tests/test_gate_registry.py::test_x"))) == []


def test_an_empty_control_breaks(arm, tmp_path):
    bad = arm(_tree(tmp_path, _ev("")))
    assert len(bad) == 1 and "without saying which" in bad[0]


def test_a_blank_control_breaks(arm, tmp_path):
    assert len(arm(_tree(tmp_path, _ev("   ")))) == 1


def test_a_null_control_breaks(arm, tmp_path):
    assert len(arm(_tree(tmp_path, _ev(None)))) == 1


def test_a_list_control_breaks(arm, tmp_path):
    assert len(arm(_tree(tmp_path, _ev(["a", "b"])))) == 1


def test_the_break_names_the_receipt_it_was_read_from(arm, tmp_path):
    root = _tree(tmp_path, _ev(""))
    assert "gates/000001/no_gate.json" in arm(root)[0]


def test_a_record_without_the_block_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, {"decision": "rejected"})) == []


def test_a_record_without_the_field_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, {"correctness_evidence": {"defect": "x"}})) == []


def test_a_block_that_is_not_an_object_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, {"correctness_evidence": ["positive_control"]})) == []


def test_a_body_that_is_not_an_object_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, raw="[]")) == []


def test_a_body_that_is_not_json_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, raw="{not json")) == []


def test_a_tree_without_gates_reports_nothing(arm, tmp_path):
    assert arm(tmp_path) == []


def test_reading_twice_gives_the_same_answer(arm, tmp_path):
    root = _tree(tmp_path, _ev(""))
    assert arm(root) == arm(root)


def test_each_breaking_receipt_is_reported(arm, tmp_path):
    for name in ("000001", "000002"):
        gate = tmp_path / "benchmarks/results/gates" / name
        gate.mkdir(parents=True)
        (gate / "no_gate.json").write_text(json.dumps(_ev("")), encoding="utf-8")
    assert len(arm(tmp_path)) == 2


def test_a_clean_receipt_beside_a_breaking_one_is_not_reported(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000002"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text(json.dumps(_ev("the control")), encoding="utf-8")
    root = _tree(tmp_path, _ev(""))
    bad = arm(root)
    assert len(bad) == 1 and "gates/000001/no_gate.json" in bad[0]


def test_the_field_is_read_beyond_the_no_gate_family(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000002"
    gate.mkdir(parents=True)
    (gate / "pytest.json").write_text(json.dumps(_ev("")), encoding="utf-8")
    assert len(arm(tmp_path)) == 1


def test_the_arm_reads_the_real_tree_clean(arm):
    assert arm(Path(__file__).resolve().parents[1]) == []
