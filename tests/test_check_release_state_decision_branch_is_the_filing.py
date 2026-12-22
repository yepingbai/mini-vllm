"""Tests for the arm that keeps a decision on the branch its filing names."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_decision_branch_is_the_proposals_it_files_unbound"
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
    base = {
        "run_id": "111111",
        "branch": BRANCH,
        "filed": ["111111-p1"],
        "tl_approval": "APPROVED:111111-p1",
    }
    base.update(kw)
    return base


def _filing(**kw):
    base = {
        "run_id": "111111",
        "branch": BRANCH,
        "proposals": [{"id": "111111-p1", "lane": "correctness"}],
    }
    base.update(kw)
    return base


def _tree(tmp_path: Path, run: str = "111111", filing=None, decision=None) -> Path:
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    if filing is not None:
        (gate / "proposals.json").write_text(json.dumps(filing), encoding="utf-8")
    if decision is not None:
        (gate / "proposals_decision.json").write_text(json.dumps(decision), encoding="utf-8")
    return tmp_path


def test_the_same_branch_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, filing=_filing(), decision=_decision())) == []


def test_a_drifting_filing_breaks(arm, tmp_path):
    root = _tree(tmp_path, filing=_filing(branch=OTHER), decision=_decision())
    bad = arm(root)
    assert len(bad) == 1 and "111111" in bad[0]


def test_the_break_names_both_branches(arm, tmp_path):
    bad = arm(_tree(tmp_path, filing=_filing(branch=OTHER), decision=_decision()))[0]
    assert OTHER in bad and BRANCH in bad


def test_surrounding_space_is_not_a_difference(arm, tmp_path):
    root = _tree(tmp_path, filing=_filing(branch=BRANCH + " "), decision=_decision())
    assert arm(root) == []


def test_a_tree_without_gate_directories_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks").mkdir()
    assert arm(tmp_path) == []


def test_a_decision_without_a_branch_is_skipped(arm, tmp_path):
    decision = _decision()
    del decision["branch"]
    assert arm(_tree(tmp_path, filing=_filing(branch=OTHER), decision=decision)) == []


def test_an_empty_decision_branch_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, filing=_filing(branch=OTHER), decision=_decision(branch="  "))
    assert arm(root) == []


def test_a_decision_branch_that_is_not_a_string_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, filing=_filing(branch=OTHER), decision=_decision(branch=7))
    assert arm(root) == []


def test_a_decision_without_a_filing_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, decision=_decision())) == []


def test_a_filing_that_is_not_an_object_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, decision=_decision())
    gate = root / "benchmarks" / "results" / "gates" / "111111"
    (gate / "proposals.json").write_text("[1, 2]", encoding="utf-8")
    assert arm(root) == []


def test_a_filing_without_a_branch_is_skipped(arm, tmp_path):
    filing = _filing()
    del filing["branch"]
    assert arm(_tree(tmp_path, filing=filing, decision=_decision())) == []


def test_an_empty_filing_branch_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, filing=_filing(branch=" "), decision=_decision())
    assert arm(root) == []


def test_a_filing_branch_that_is_not_a_string_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, filing=_filing(branch=None), decision=_decision())
    assert arm(root) == []


def test_two_disagreeing_directories_are_both_reported(arm, tmp_path):
    root = _tree(tmp_path, filing=_filing(branch=OTHER), decision=_decision())
    _tree(root, run="222222", filing=_filing(run_id="222222", branch=BRANCH),
          decision=_decision(run_id="222222", branch=OTHER))
    assert len(arm(root)) == 2


def test_a_prerelease_filing_is_reported(arm, tmp_path):
    root = _tree(tmp_path, filing=_filing(branch="prerelease"), decision=_decision())
    bad = arm(root)
    assert len(bad) == 1 and "'prerelease'" in bad[0]


def test_the_archive_filed_every_decision_on_its_own_branch(arm):
    assert arm(ROOT) == []


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_decision_branch_is_the_proposals_it_files = "
        "_decision_branch_is_the_proposals_it_files_unbound(root)\n"
    ) in source
    assert "a decision names a branch its own filing does not: " in source
    assert arm(_tree(tmp_path, filing=_filing(), decision=_decision())) == []
