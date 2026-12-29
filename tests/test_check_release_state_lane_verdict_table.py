"""Arm 608: a lane verdict table approves at most one lane."""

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
    return checked._a_lane_verdict_table_approves_at_most_one_lane_unbound


def _record(tmp_path: Path, payload, run="000001"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals_decision.json").write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def _table(**verdicts):
    return {"lane_verdicts": verdicts}


def test_one_approval_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _table(laneA="APPROVED", laneB="REJECTED"))) == []


def test_no_approval_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _table(laneA="REJECTED", laneB="REJECTED_QUEUED"))) == []


def test_an_empty_table_passes(arm, tmp_path):
    assert arm(_record(tmp_path, {"lane_verdicts": {}})) == []


def test_a_withdrawn_approval_alone_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _table(laneA="APPROVED_THEN_WITHDRAWN"))) == []


def test_two_approvals_break(arm, tmp_path):
    bad = arm(_record(tmp_path, _table(laneA="APPROVED", laneB="APPROVED")))
    assert len(bad) == 1
    assert "approves 2 lanes" in bad[0]


def test_an_approval_and_a_withdrawal_break(arm, tmp_path):
    bad = arm(_record(tmp_path, _table(laneA="APPROVED", laneB="APPROVED_THEN_WITHDRAWN")))
    assert len(bad) == 1


def test_lower_case_approval_is_read(arm, tmp_path):
    bad = arm(_record(tmp_path, _table(laneA="approved", laneB="APPROVED")))
    assert len(bad) == 1


def test_the_message_names_the_file(arm, tmp_path):
    bad = arm(_record(tmp_path, _table(laneA="APPROVED", laneB="APPROVED"), run="121212"))
    assert "121212/proposals_decision.json" in bad[0]


def test_a_verdict_that_merely_mentions_approval_does_not_count(arm, tmp_path):
    payload = _table(laneA="APPROVED", laneB="REJECTED_QUEUED", laneC="AUDIT")
    assert arm(_record(tmp_path, payload)) == []


def test_a_numeric_verdict_is_not_a_word(arm, tmp_path):
    assert arm(_record(tmp_path, _table(laneA="APPROVED", laneB=1))) == []


def test_a_structured_verdict_is_not_a_word(arm, tmp_path):
    payload = _table(laneA="APPROVED")
    payload["lane_verdicts"]["laneB"] = {"verdict": "APPROVED"}
    assert arm(_record(tmp_path, payload)) == []


def test_a_record_without_a_table_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, {"decision": "rejected"})) == []


def test_a_table_that_is_a_list_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, {"lane_verdicts": ["APPROVED", "APPROVED"]})) == []


def test_three_approvals_report_one_break(arm, tmp_path):
    bad = arm(_record(tmp_path, _table(a="APPROVED", b="APPROVED", c="APPROVED")))
    assert len(bad) == 1
    assert "approves 3 lanes" in bad[0]


def test_a_tree_without_gates_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_two_tables_report_two_breaks(arm, tmp_path):
    _record(tmp_path, _table(a="APPROVED", b="APPROVED"), run="000001")
    _record(tmp_path, _table(c="APPROVED", d="APPROVED"), run="000002")
    assert len(arm(tmp_path)) == 2


def test_one_good_table_and_one_bad_table_report_one_break(arm, tmp_path):
    _record(tmp_path, _table(a="APPROVED", b="REJECTED"), run="000001")
    _record(tmp_path, _table(c="APPROVED", d="APPROVED"), run="000002")
    assert len(arm(tmp_path)) == 1


def test_the_arm_is_named_in_the_report(arm):
    source = CHECKER.read_text(encoding="utf-8")
    assert "bad_a_lane_verdict_table_approves_at_most_one_lane," in source
    assert arm.__name__.endswith("_unbound")
