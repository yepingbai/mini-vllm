"""Tests for the arm that keeps a decision on the branch its receipt ran on."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_decision_branch_is_the_receipt_beside_it_unbound"
BRANCH = "bench-dev-improved-111111-agent1"
OTHER = "bench-dev-improved-999999-agent1"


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
    base = {"run_id": "111111", "branch": BRANCH, "filed": ["111111-p1"]}
    base.update(kw)
    return base


def _receipt(**kw):
    base = {"run_id": "111111", "kind": "no_gate", "branch": BRANCH, "base_sha": "a" * 40}
    base.update(kw)
    return base


def _tree(tmp_path: Path, run: str = "111111", decision=None, receipt=None,
          receipt_name: str = "no_gate.json") -> Path:
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    if decision is not None:
        (gate / "proposals_decision.json").write_text(json.dumps(decision), encoding="utf-8")
    if receipt is not None:
        (gate / receipt_name).write_text(json.dumps(receipt), encoding="utf-8")
    return tmp_path


def test_the_same_branch_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, decision=_decision(), receipt=_receipt())) == []


def test_a_drifting_receipt_breaks(arm, tmp_path):
    root = _tree(tmp_path, decision=_decision(), receipt=_receipt(branch=OTHER))
    bad = arm(root)
    assert len(bad) == 1 and "111111" in bad[0]


def test_the_break_names_both_branches(arm, tmp_path):
    bad = arm(_tree(tmp_path, decision=_decision(), receipt=_receipt(branch=OTHER)))[0]
    assert OTHER in bad and BRANCH in bad


def test_surrounding_space_is_not_a_difference(arm, tmp_path):
    root = _tree(tmp_path, decision=_decision(branch=BRANCH + " "), receipt=_receipt())
    assert arm(root) == []


def test_a_tree_without_gate_directories_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks").mkdir()
    assert arm(tmp_path) == []


def test_a_decision_without_a_branch_is_skipped(arm, tmp_path):
    decision = _decision()
    del decision["branch"]
    assert arm(_tree(tmp_path, decision=decision, receipt=_receipt(branch=OTHER))) == []


def test_an_empty_decision_branch_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, decision=_decision(branch=" "), receipt=_receipt(branch=OTHER))
    assert arm(root) == []


def test_a_decision_branch_that_is_not_a_string_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, decision=_decision(branch=True), receipt=_receipt(branch=OTHER))
    assert arm(root) == []


def test_a_decision_without_a_receipt_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, decision=_decision(branch=OTHER))) == []


def test_a_receipt_that_is_not_an_object_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, decision=_decision(branch=OTHER))
    gate = root / "benchmarks" / "results" / "gates" / "111111"
    (gate / "no_gate.json").write_text("{oops", encoding="utf-8")
    assert arm(root) == []


def test_a_receipt_without_a_branch_is_skipped(arm, tmp_path):
    receipt = _receipt()
    del receipt["branch"]
    assert arm(_tree(tmp_path, decision=_decision(branch=OTHER), receipt=receipt)) == []


def test_an_empty_receipt_branch_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, decision=_decision(branch=OTHER), receipt=_receipt(branch="  "))
    assert arm(root) == []


def test_a_receipt_branch_that_is_not_a_string_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, decision=_decision(branch=OTHER), receipt=_receipt(branch=3.5))
    assert arm(root) == []


def test_a_gate_receipt_is_read_like_a_no_gate_one(arm, tmp_path):
    root = _tree(tmp_path, decision=_decision(branch=OTHER), receipt=_receipt(kind="gate"),
                 receipt_name="gate.json")
    bad = arm(root)
    assert len(bad) == 1 and "gate.json" in bad[0]


def test_two_disagreeing_directories_are_both_reported(arm, tmp_path):
    root = _tree(tmp_path, decision=_decision(), receipt=_receipt(branch=OTHER))
    _tree(root, run="222222", decision=_decision(run_id="222222", branch=BRANCH),
          receipt=_receipt(run_id="222222", branch=OTHER))
    assert len(arm(root)) == 2


def test_the_archive_runs_every_decided_round_on_one_branch(arm):
    assert arm(ROOT) == []


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_decision_branch_is_the_receipt_beside_it = "
        "_decision_branch_is_the_receipt_beside_it_unbound(root)\n"
    ) in source
    assert "a decision names a branch its receipt does not: " in source
    assert arm(_tree(tmp_path, decision=_decision(), receipt=_receipt())) == []
