"""Tests for the approval-naming arm: both spellings name the same proposal."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._a_decision_names_the_proposal_it_approved_unbound


def write_decision(root: Path, run_id: str, approved: object, stated: object) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    doc = {"approved": approved}
    if stated is not None:
        doc["approved_proposal"] = stated
    (gates / "proposals_decision.json").write_text(json.dumps(doc), encoding="utf-8")


def test_one_proposal_named_twice_is_silent(tmp_path: Path) -> None:
    write_decision(tmp_path, "101830", {"id": "101830-p1"}, "101830-p1")
    assert arm(tmp_path) == []


def test_a_second_name_is_reported(tmp_path: Path) -> None:
    write_decision(tmp_path, "101830", {"id": "101830-p1"}, "101830-p3")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "101830" in bad[0]
    assert "101830-p1" in bad[0]
    assert "101830-p3" in bad[0]


def test_the_two_names_are_read_trimmed(tmp_path: Path) -> None:
    write_decision(tmp_path, "101830", {"id": " 101830-p1 "}, "101830-p1")
    assert arm(tmp_path) == []


def test_a_missing_approved_proposal_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "101830", {"id": "101830-p1"}, None)
    assert arm(tmp_path) == []


def test_a_null_approved_proposal_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "101830", {"id": "101830-p1"}, None)
    gates = tmp_path / "benchmarks" / "results" / "gates" / "101830"
    (gates / "proposals_decision.json").write_text(
        json.dumps({"approved": {"id": "101830-p1"}, "approved_proposal": None}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_blank_approved_proposal_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "101830", {"id": "101830-p1"}, "   ")
    assert arm(tmp_path) == []


def test_a_non_string_approved_proposal_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "101830", {"id": "101830-p1"}, 3)
    assert arm(tmp_path) == []


def test_an_approved_id_without_an_object_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "101830", "101830-p1", "101830-p3")
    assert arm(tmp_path) == []


def test_a_missing_approved_id_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "101830", {}, "101830-p3")
    assert arm(tmp_path) == []


def test_a_null_approved_id_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "101830", {"id": None}, "101830-p3")
    assert arm(tmp_path) == []


def test_a_blank_approved_id_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "101830", {"id": "  "}, "101830-p3")
    assert arm(tmp_path) == []


def test_a_non_string_approved_id_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "101830", {"id": 1}, "101830-p3")
    assert arm(tmp_path) == []


def test_a_decision_without_an_approval_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "101830"
    gates.mkdir(parents=True)
    (gates / "proposals_decision.json").write_text(
        json.dumps({"approved": None, "approved_proposal": "101830-p1"}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_non_object_decision_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "101830"
    gates.mkdir(parents=True)
    (gates / "proposals_decision.json").write_text("[1]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_gates_tree_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_every_decision_is_read(tmp_path: Path) -> None:
    write_decision(tmp_path, "101830", {"id": "101830-p1"}, "101830-p1")
    write_decision(tmp_path, "095133", {"id": "095133-p1"}, "095133-p1")
    assert arm(tmp_path) == []


def test_a_bad_decision_beside_a_good_one_is_reported_once(tmp_path: Path) -> None:
    write_decision(tmp_path, "101830", {"id": "101830-p1"}, "101830-p1")
    write_decision(tmp_path, "095133", {"id": "095133-p1"}, "095133-p2")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "095133" in bad[0]


def test_the_arm_is_wired_into_the_report(tmp_path: Path) -> None:
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    wire = "    bad_a_decision_names_the_proposal_it_approved = _a_decision_names_the_proposal_it_approved_unbound(root)\n"
    assert source.count(wire) == 1
    assert (
        "not bad_a_decision_names_the_proposal_it_approved, "
        '"a decision names a different proposal in approved_proposal'
    ) in source
