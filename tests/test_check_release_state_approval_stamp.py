"""A receipt's approval stamp must name the proposal it says it approved."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_approval_stamp_names_the_proposal_it_approved_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


def _receipt(root: Path, run: str, stamp, approved, name: str = "no_gate.json") -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    doc = {"approval": {"approval": stamp}, "proposals": {"approved": approved}}
    (gate / name).write_text(json.dumps(doc), encoding="utf-8")
    return root


def test_a_stamp_naming_its_own_proposal_is_green(checked, tmp_path):
    _receipt(tmp_path, "200750", "APPROVED:200750-p1", "200750-p1")
    assert checked._approval_stamp_names_the_proposal_it_approved_unbound(tmp_path) == []


def test_a_gate_receipt_is_read_too(checked, tmp_path):
    _receipt(tmp_path, "200750", "APPROVED:200750-p1", "200750-p1", name="gate.json")
    assert checked._approval_stamp_names_the_proposal_it_approved_unbound(tmp_path) == []


def test_a_copied_stamp_is_reported(checked, tmp_path):
    _receipt(tmp_path, "200750", "APPROVED:032156-p1", "200750-p1")
    findings = checked._approval_stamp_names_the_proposal_it_approved_unbound(tmp_path)
    assert len(findings) == 1
    assert "200750" in findings[0]
    assert "032156-p1" in findings[0]


def test_the_name_is_reported_with_the_stamp(checked, tmp_path):
    _receipt(tmp_path, "200750", "APPROVED:032156-p1", "200750-p1", name="gate.json")
    findings = checked._approval_stamp_names_the_proposal_it_approved_unbound(tmp_path)
    assert len(findings) == 1
    assert "gate.json" in findings[0]


def test_a_grandfathered_round_is_not_judged(checked, tmp_path):
    _receipt(tmp_path, "034305", "APPROVED:032156-p1", "034305-p1")
    assert checked._approval_stamp_names_the_proposal_it_approved_unbound(tmp_path) == []


def test_a_longer_stamp_that_contains_the_id_is_green(checked, tmp_path):
    _receipt(tmp_path, "200750", "APPROVED:200750-p1 (one variable)", "200750-p1")
    assert checked._approval_stamp_names_the_proposal_it_approved_unbound(tmp_path) == []


def test_a_blank_stamp_is_not_judged(checked, tmp_path):
    _receipt(tmp_path, "200750", "   ", "200750-p1")
    assert checked._approval_stamp_names_the_proposal_it_approved_unbound(tmp_path) == []


def test_a_missing_approved_id_is_not_judged(checked, tmp_path):
    _receipt(tmp_path, "200750", "APPROVED:032156-p1", None)
    assert checked._approval_stamp_names_the_proposal_it_approved_unbound(tmp_path) == []


def test_a_receipt_without_an_approval_block_is_not_judged(checked, tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "200750"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "no_gate.json").write_text(
        json.dumps({"proposals": {"approved": "200750-p1"}}), encoding="utf-8"
    )
    assert checked._approval_stamp_names_the_proposal_it_approved_unbound(tmp_path) == []


def test_a_receipt_without_a_proposals_block_is_not_judged(checked, tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "200750"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "no_gate.json").write_text(
        json.dumps({"approval": {"approval": "APPROVED:032156-p1"}}), encoding="utf-8"
    )
    assert checked._approval_stamp_names_the_proposal_it_approved_unbound(tmp_path) == []


def test_an_approval_block_that_is_not_an_object_is_not_judged(checked, tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "200750"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "no_gate.json").write_text(
        json.dumps({"approval": "APPROVED:032156-p1", "proposals": {"approved": "200750-p1"}}),
        encoding="utf-8",
    )
    assert checked._approval_stamp_names_the_proposal_it_approved_unbound(tmp_path) == []


def test_a_receipt_that_is_not_an_object_is_not_judged(checked, tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "200750"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "no_gate.json").write_text(json.dumps(["200750"]), encoding="utf-8")
    assert checked._approval_stamp_names_the_proposal_it_approved_unbound(tmp_path) == []


def test_the_real_archive_still_passes(checked):
    assert checked._approval_stamp_names_the_proposal_it_approved_unbound(ROOT) == []
