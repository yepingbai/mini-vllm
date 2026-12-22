"""Tests for the arm that keeps a receipt and its decision on one base."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_receipt_base_sha_is_the_decision_beside_it_unbound"
BASE = "1c56e137cbb20e89939b28d2b38cb8657eb98051"
OTHER = "08767da0c031a520090eba3f8b5f6b9845697b28"


def _module():
    spec = importlib.util.spec_from_file_location(
        "release_state_under_test", ROOT / "scripts" / "check_release_state.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def arm():
    return getattr(_module(), ARM)


def _decision(**kw):
    base = {"run_id": "111111", "base_sha": BASE, "tl_approval": "APPROVED:111111-p1"}
    base.update(kw)
    return base


def _receipt(**kw):
    base = {"run_id": "111111", "kind": "no_gate", "base_sha": BASE}
    base.update(kw)
    return base


def _tree(
    tmp_path: Path,
    run: str = "111111",
    receipt=None,
    decision=None,
    receipt_name: str = "no_gate.json",
) -> Path:
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    if receipt is not None:
        (gate / receipt_name).write_text(json.dumps(receipt), encoding="utf-8")
    if decision is not None:
        (gate / "proposals_decision.json").write_text(json.dumps(decision), encoding="utf-8")
    return tmp_path


def test_the_same_base_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, receipt=_receipt(), decision=_decision())) == []


def test_a_drifting_receipt_breaks(arm, tmp_path):
    root = _tree(tmp_path, receipt=_receipt(base_sha=OTHER), decision=_decision())
    bad = arm(root)
    assert len(bad) == 1 and "111111" in bad[0]


def test_the_break_names_both_bases(arm, tmp_path):
    bad = arm(_tree(tmp_path, receipt=_receipt(base_sha=OTHER), decision=_decision()))[0]
    assert OTHER in bad and BASE in bad


def test_a_short_sha_prefix_is_not_a_difference(arm, tmp_path):
    root = _tree(tmp_path, receipt=_receipt(base_sha=BASE[:12]), decision=_decision())
    assert arm(root) == []


def test_a_tree_without_gate_directories_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks").mkdir()
    assert arm(tmp_path) == []


def test_a_decision_without_a_base_is_skipped(arm, tmp_path):
    decision = _decision()
    del decision["base_sha"]
    assert arm(_tree(tmp_path, receipt=_receipt(base_sha=OTHER), decision=decision)) == []


def test_a_receipt_without_a_base_is_skipped(arm, tmp_path):
    receipt = _receipt()
    del receipt["base_sha"]
    assert arm(_tree(tmp_path, receipt=receipt, decision=_decision(base_sha=OTHER))) == []


def test_a_directory_without_a_receipt_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, decision=_decision())) == []


def test_blank_bases_are_skipped(arm, tmp_path):
    root = _tree(tmp_path, receipt=_receipt(base_sha="  "), decision=_decision(base_sha=" "))
    assert arm(root) == []


def test_a_base_that_is_not_a_string_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, receipt=_receipt(base_sha=3), decision=_decision(base_sha=None))
    assert arm(root) == []


def test_a_gate_receipt_is_read_like_a_no_gate_one(arm, tmp_path):
    root = _tree(
        tmp_path,
        receipt=_receipt(kind="gate"),
        decision=_decision(),
        receipt_name="gate.json",
    )
    assert arm(root) == []


def test_a_drifting_gate_receipt_breaks(arm, tmp_path):
    root = _tree(
        tmp_path,
        receipt=_receipt(kind="gate", base_sha=OTHER),
        decision=_decision(),
        receipt_name="gate.json",
    )
    bad = arm(root)
    assert len(bad) == 1 and "gate.json" in bad[0]


def test_a_decision_that_is_not_an_object_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "111111"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text(json.dumps(_receipt(base_sha=OTHER)), encoding="utf-8")
    (gate / "proposals_decision.json").write_text("[1, 2]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_two_disagreeing_directories_are_both_reported(arm, tmp_path):
    root = _tree(tmp_path, receipt=_receipt(base_sha=OTHER), decision=_decision())
    _tree(root, run="222222", receipt=_receipt(run_id="222222", base_sha=BASE),
          decision=_decision(run_id="222222", base_sha=OTHER))
    assert len(arm(root)) == 2


def test_the_archive_states_one_base_on_both_sides(arm):
    assert arm(ROOT) == []


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_receipt_base_sha_is_the_decision_beside_it = "
        "_receipt_base_sha_is_the_decision_beside_it_unbound(root)\n"
    ) in source
    assert "a receipt and the decision beside it start from two bases: " in source
    assert arm(_tree(tmp_path, receipt=_receipt(), decision=_decision())) == []


def test_a_receipt_that_is_not_an_object_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, decision=_decision(base_sha=OTHER))
    gate = root / "benchmarks" / "results" / "gates" / "111111"
    (gate / "no_gate.json").write_text("null", encoding="utf-8")
    assert arm(root) == []
