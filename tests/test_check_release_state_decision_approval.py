"""Tests for the arm that makes a decision approve a proposal it files."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_decision_approves_a_proposal_it_files_unbound"
IDS = ["111111-p1", "111111-p2", "111111-p3"]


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


def _tree(tmp_path: Path, run: str = "111111", filed=None, approved="111111-p1",
          decision=True) -> Path:
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    if decision:
        body = {"run_id": run} if approved is None else {
            "run_id": run,
            "proposals": {"filed": list(IDS if filed is None else filed),
                          "approved": approved},
        }
        (gate / "proposals_decision.json").write_text(json.dumps(body), encoding="utf-8")
    return tmp_path


def test_an_approved_id_inside_the_filing_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path)) == []


def test_approving_another_filed_id_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, approved="111111-p2")) == []


def test_a_single_proposal_round_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, filed=["111111-p1"], approved="111111-p1")) == []


def test_approving_an_unfiled_id_breaks(arm, tmp_path):
    bad = arm(_tree(tmp_path, approved="111111-p9"))
    assert len(bad) == 1


def test_the_break_names_the_run(arm, tmp_path):
    assert "111111" in arm(_tree(tmp_path, approved="111111-p9"))[0]


def test_the_break_names_the_unfiled_approval(arm, tmp_path):
    assert "111111-p9" in arm(_tree(tmp_path, approved="111111-p9"))[0]


def test_the_break_lists_the_filed_ids(arm, tmp_path):
    message = arm(_tree(tmp_path, approved="111111-p9"))[0]
    assert "111111-p1, 111111-p2, 111111-p3" in message


def test_an_undecided_round_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, approved="")) == []


def test_a_decision_without_proposals_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, approved=None)) == []


def test_a_non_string_approval_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, approved=["111111-p9"])) == []


def test_an_empty_filing_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, filed=[], approved="111111-p9")) == []


def test_a_filing_of_non_strings_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, filed=[1, 2], approved="111111-p9")) == []


def test_a_decision_that_is_not_an_object_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, decision=False)
    gate = root / "benchmarks" / "results" / "gates" / "111111"
    (gate / "proposals_decision.json").write_text("null", encoding="utf-8")
    assert arm(root) == []


def test_a_round_without_a_decision_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, decision=False)) == []


def test_a_tree_without_gates_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks").mkdir()
    assert arm(tmp_path) == []


def test_every_archived_decision_is_silent(arm):
    assert arm(ROOT) == []


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_decision_approves_a_proposal_it_files = "
        "_decision_approves_a_proposal_it_files_unbound(root)\n"
    ) in source
    assert "a decision approves a proposal it does not file: " in source
    assert arm(_tree(tmp_path)) == []
