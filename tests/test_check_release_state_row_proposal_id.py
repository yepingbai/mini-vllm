"""Tests for the arm that makes a row's credited proposal one its decision filed."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_row_proposal_id_is_one_the_decision_filed_unbound"
FILED = ["111111-p1", "111111-p2", "111111-p3"]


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


def _tree(tmp_path: Path, run: str = "111111", credited="111111-p1", decision=None) -> Path:
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(json.dumps({"run_id": run, "proposal_id": credited}), encoding="utf-8")
    if decision is None:
        decision = {"run_id": run, "filed": list(FILED)}
    if decision is not False:
        (gate / "proposals_decision.json").write_text(json.dumps(decision), encoding="utf-8")
    return tmp_path


def test_a_credited_filed_proposal_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path)) == []


def test_the_last_filed_proposal_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, credited="111111-p3")) == []


def test_a_second_listed_but_unfiled_proposal_breaks(arm, tmp_path):
    bad = arm(_tree(tmp_path, credited="111111-p9"))
    assert len(bad) == 1 and "111111" in bad[0]


def test_the_break_names_the_credited_id(arm, tmp_path):
    assert "'111111-p9'" in arm(_tree(tmp_path, credited="111111-p9"))[0]


def test_the_break_names_the_filing(arm, tmp_path):
    bad = arm(_tree(tmp_path, credited="111111-p9"))[0]
    assert "'111111-p1'" in bad and "'111111-p3'" in bad


def test_a_row_without_a_credit_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, decision=False)
    ledger = root / "benchmarks" / "ledger" / "111111.json"
    ledger.write_text(json.dumps({"run_id": "111111"}), encoding="utf-8")
    gate = root / "benchmarks" / "results" / "gates" / "111111"
    (gate / "proposals_decision.json").write_text(json.dumps({"filed": list(FILED)}), encoding="utf-8")
    assert arm(root) == []


def test_a_blank_credit_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, credited="   ")) == []


def test_a_non_string_credit_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, credited=7)) == []


def test_a_round_without_a_decision_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, credited="111111-p9", decision=False)) == []


def test_a_decision_without_a_filing_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, credited="111111-p9", decision={"run_id": "111111"})) == []


def test_an_empty_filing_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, credited="111111-p9", decision={"filed": []})) == []


def test_a_filing_of_non_strings_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, credited="111111-p9", decision={"filed": [1, 2]})) == []


def test_a_decision_that_is_not_an_object_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, credited="111111-p9", decision=False)
    gate = root / "benchmarks" / "results" / "gates" / "111111"
    (gate / "proposals_decision.json").write_text("null", encoding="utf-8")
    assert arm(root) == []


def test_a_row_that_is_not_an_object_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, credited="111111-p9", decision=False)
    (root / "benchmarks" / "ledger" / "111111.json").write_text("[]", encoding="utf-8")
    gate = root / "benchmarks" / "results" / "gates" / "111111"
    (gate / "proposals_decision.json").write_text(json.dumps({"filed": list(FILED)}), encoding="utf-8")
    assert arm(root) == []


def test_a_tree_without_gates_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    (tmp_path / "benchmarks" / "ledger" / "111111.json").write_text(
        json.dumps({"proposal_id": "111111-p9"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_grandfathered_round_is_silent(arm, tmp_path):
    run = "151003"
    assert arm(_tree(tmp_path, run=run, credited="profile-attribution")) == []


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_row_proposal_id_is_one_the_decision_filed = "
        "_row_proposal_id_is_one_the_decision_filed_unbound(root)\n"
    ) in source
    assert "a row credits a proposal its decision never filed: " in source
    assert arm(_tree(tmp_path)) == []
