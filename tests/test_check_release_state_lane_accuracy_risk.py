"""Arm 601: a lane the TL approved declares no accuracy risk."""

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
    return checked._a_lane_the_tl_approved_declares_no_accuracy_risk_unbound


def _lane(tmp_path: Path, payload, name="lane_p1.json", run="000001") -> Path:
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def test_an_approved_lane_with_no_risk_passes(arm, tmp_path):
    assert arm(_lane(tmp_path, {"tl_decision": "approved", "accuracy_risk": "none"})) == []


def test_a_trailing_period_passes(arm, tmp_path):
    assert arm(_lane(tmp_path, {"tl_decision": "approved", "accuracy_risk": "none."})) == []


def test_an_annotated_none_passes(arm, tmp_path):
    root = _lane(tmp_path, {
        "tl_decision": "approved",
        "accuracy_risk": "none; no engine, kernel, sampler or golden byte moves.",
    })
    assert arm(root) == []


def test_a_zero_risk_passes(arm, tmp_path):
    assert arm(_lane(tmp_path, {"tl_decision": "approved", "accuracy_risk": "zero"})) == []


def test_an_uppercase_approval_passes(arm, tmp_path):
    assert arm(_lane(tmp_path, {"tl_decision": "APPROVED", "accuracy_risk": "none"})) == []


def test_an_accepted_lane_with_no_risk_passes(arm, tmp_path):
    assert arm(_lane(tmp_path, {"tl_decision": "ACCEPTED AS METHOD", "accuracy_risk": "none"})) == []


def test_a_rejected_lane_with_high_risk_passes(arm, tmp_path):
    root = _lane(tmp_path, {
        "tl_decision": "rejected",
        "accuracy_risk": "high: any change to admission order reorders the KV mirror.",
    })
    assert arm(root) == []


def test_an_approved_lane_with_high_risk_breaks(arm, tmp_path):
    bad = arm(_lane(tmp_path, {
        "tl_decision": "approved",
        "accuracy_risk": "high: block-table layout changes move greedy tokens.",
    }))
    assert len(bad) == 1 and "000001/lane_p1.json" in bad[0]


def test_the_message_quotes_the_risk(arm, tmp_path):
    bad = arm(_lane(tmp_path, {
        "tl_decision": "approved",
        "accuracy_risk": "high: block-table layout changes move greedy tokens.",
    }))
    assert "high: block-table" in bad[0]


def test_an_approved_lane_with_unknown_risk_breaks(arm, tmp_path):
    bad = arm(_lane(tmp_path, {"tl_decision": "approved", "accuracy_risk": "medium"}))
    assert len(bad) == 1


def test_a_non_string_risk_is_skipped(arm, tmp_path):
    assert arm(_lane(tmp_path, {"tl_decision": "approved", "accuracy_risk": 0})) == []


def test_a_non_string_decision_is_skipped(arm, tmp_path):
    assert arm(_lane(tmp_path, {"tl_decision": True, "accuracy_risk": "high"})) == []


def test_a_lane_without_a_risk_is_skipped(arm, tmp_path):
    assert arm(_lane(tmp_path, {"tl_decision": "approved"})) == []


def test_a_lane_without_a_decision_is_skipped(arm, tmp_path):
    assert arm(_lane(tmp_path, {"accuracy_risk": "high"})) == []


def test_a_document_that_is_not_an_object_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "lane_p1.json").write_text(json.dumps(["x"]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_gates_directory_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_a_plain_lane_file_is_ignored(arm, tmp_path):
    root = _lane(tmp_path, {"tl_decision": "approved", "accuracy_risk": "high"}, name="lane_l1.json")
    assert arm(root) == []


def test_two_approved_high_risk_lanes_are_both_reported(arm, tmp_path):
    _lane(tmp_path, {"tl_decision": "approved", "accuracy_risk": "high"})
    _lane(tmp_path, {"tl_decision": "approved", "accuracy_risk": "high"}, name="lane_p2.json")
    assert len(arm(tmp_path)) == 2
