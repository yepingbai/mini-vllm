"""Arm 600: a lane the TL approved is the proposal its run approved."""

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
    return checked._a_lane_approved_by_the_tl_is_the_proposal_the_run_approved_unbound


def _run(tmp_path: Path, approved: str, run: str = "000001") -> Path:
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals_decision.json").write_text(
        json.dumps({"approved_proposal": approved}), encoding="utf-8"
    )
    return gate


def _lane(gate: Path, name: str, payload) -> None:
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")


def test_the_approved_lane_passes(arm, tmp_path):
    gate = _run(tmp_path, "000001-p3")
    _lane(gate, "lane_p3.json", {"proposal_id": "000001-p3", "tl_decision": "approved"})
    assert arm(tmp_path) == []


def test_a_rejected_lane_passes(arm, tmp_path):
    gate = _run(tmp_path, "000001-p3")
    _lane(gate, "lane_p1.json", {"proposal_id": "000001-p1", "tl_decision": "rejected"})
    assert arm(tmp_path) == []


def test_several_lanes_pass(arm, tmp_path):
    gate = _run(tmp_path, "000001-p2")
    _lane(gate, "lane_p1.json", {"proposal_id": "000001-p1", "tl_decision": "rejected"})
    _lane(gate, "lane_p2.json", {"proposal_id": "000001-p2", "tl_decision": "approved"})
    _lane(gate, "lane_p3.json", {"proposal_id": "000001-p3", "tl_decision": "rejected"})
    assert arm(tmp_path) == []


def test_an_approved_nested_form_passes(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals_decision.json").write_text(
        json.dumps({"approved": {"id": "000001-p1", "title": "t"}}), encoding="utf-8"
    )
    _lane(gate, "lane_p1.json", {"proposal_id": "000001-p1", "tl_decision": "approved"})
    assert arm(tmp_path) == []


def test_an_approved_lane_on_another_id_breaks(arm, tmp_path):
    gate = _run(tmp_path, "000001-p3")
    _lane(gate, "lane_p1.json", {"proposal_id": "000001-p1", "tl_decision": "approved"})
    bad = arm(tmp_path)
    assert len(bad) == 1 and "000001/lane_p1.json" in bad[0]


def test_the_message_names_the_approved_proposal(arm, tmp_path):
    gate = _run(tmp_path, "000001-p3")
    _lane(gate, "lane_p1.json", {"proposal_id": "000001-p1", "tl_decision": "approved"})
    bad = arm(tmp_path)
    assert "000001-p3" in bad[0] and "000001-p1" in bad[0]


def test_a_rejected_lane_on_the_approved_id_breaks(arm, tmp_path):
    gate = _run(tmp_path, "000001-p3")
    _lane(gate, "lane_p3.json", {"proposal_id": "000001-p3", "tl_decision": "rejected"})
    assert len(arm(tmp_path)) == 1


def test_an_annotated_rejection_passes(arm, tmp_path):
    gate = _run(tmp_path, "000001-p2")
    _lane(gate, "lane_p1.json", {
        "proposal_id": "000001-p1",
        "tl_decision": "REJECTED (no admissible proposal)",
    })
    assert arm(tmp_path) == []


def test_a_word_checked_without_a_decision_file_breaks(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True, exist_ok=True)
    _lane(gate, "lane_p1.json", {"proposal_id": "000001-p1", "tl_decision": "deferred"})
    assert len(arm(tmp_path)) == 1


def test_a_lane_without_a_tl_decision_is_skipped(arm, tmp_path):
    gate = _run(tmp_path, "000001-p1")
    _lane(gate, "lane_p1.json", {"proposal_id": "000001-p1", "verdict": "proposed"})
    assert arm(tmp_path) == []


def test_a_lane_without_a_proposal_id_is_skipped(arm, tmp_path):
    gate = _run(tmp_path, "000001-p1")
    _lane(gate, "lane_p1.json", {"tl_decision": "approved"})
    assert arm(tmp_path) == []


def test_a_run_without_an_approved_proposal_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals_decision.json").write_text(json.dumps({"approved": None}), encoding="utf-8")
    _lane(gate, "lane_p1.json", {"proposal_id": "000001-p1", "tl_decision": "approved"})
    assert arm(tmp_path) == []


def test_a_lane_with_no_decision_file_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True, exist_ok=True)
    _lane(gate, "lane_p1.json", {"proposal_id": "000001-p1", "tl_decision": "approved"})
    assert arm(tmp_path) == []


def test_a_decision_file_that_is_not_an_object_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals_decision.json").write_text(json.dumps([]), encoding="utf-8")
    _lane(gate, "lane_p1.json", {"proposal_id": "000001-p1", "tl_decision": "approved"})
    assert arm(tmp_path) == []


def test_a_lane_document_that_is_not_an_object_is_skipped(arm, tmp_path):
    gate = _run(tmp_path, "000001-p1")
    (gate / "lane_p1.json").write_text(json.dumps(["x"]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_string_tl_decision_is_skipped(arm, tmp_path):
    gate = _run(tmp_path, "000001-p1")
    _lane(gate, "lane_p1.json", {"proposal_id": "000001-p1", "tl_decision": 1})
    assert arm(tmp_path) == []


def test_a_missing_gates_directory_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_a_plain_lane_file_is_ignored(arm, tmp_path):
    gate = _run(tmp_path, "000001-p1")
    _lane(gate, "lane_l1.json", {"proposal_id": "000001-p1", "tl_decision": "approved"})
    assert arm(tmp_path) == []
