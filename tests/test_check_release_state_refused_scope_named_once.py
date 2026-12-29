"""Arm 590: a refused scope is named once and carries a reason."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

CHECKER = Path(__file__).resolve().parents[1] / "scripts/check_release_state.py"


@pytest.fixture(scope="module")
def arm():
    spec = importlib.util.spec_from_file_location("checker_under_test", CHECKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._a_refused_scope_is_named_once_with_a_reason_unbound


def _tree(tmp_path: Path, record=None, raw=None) -> Path:
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals_decision.json").write_text(
        raw if raw is not None else json.dumps(record), encoding="utf-8"
    )
    return tmp_path


def _one(**entry) -> dict:
    return {"rejected_scope": [{"id": "perf-gate", "reason": "no lever reaches the bar", **entry}]}


def test_a_named_scope_with_a_reason_passes(arm, tmp_path):
    assert arm(_tree(tmp_path, _one())) == []


def test_two_distinct_scopes_pass(arm, tmp_path):
    record = {"rejected_scope": [
        {"id": "perf-gate", "reason": "no lever"},
        {"id": "prefetch", "reason": "measured flat"},
    ]}
    assert arm(_tree(tmp_path, record)) == []


def test_the_same_scope_twice_breaks(arm, tmp_path):
    record = {"rejected_scope": [
        {"id": "perf-gate", "reason": "no lever"},
        {"id": "perf-gate", "reason": "still no lever"},
    ]}
    bad = arm(_tree(tmp_path, record))
    assert len(bad) == 1 and "twice" in bad[0]


def test_the_break_names_the_run_it_was_read_from(arm, tmp_path):
    record = {"rejected_scope": [{"id": "x", "reason": "a"}, {"id": "x", "reason": "b"}]}
    assert "gates/000001/proposals_decision.json" in arm(_tree(tmp_path, record))[0]


def test_a_missing_reason_breaks(arm, tmp_path):
    record = {"rejected_scope": [{"id": "perf-gate"}]}
    bad = arm(_tree(tmp_path, record))
    assert len(bad) == 1 and "without a reason" in bad[0]


def test_an_empty_reason_breaks(arm, tmp_path):
    record = {"rejected_scope": [{"id": "perf-gate", "reason": "   "}]}
    assert len(arm(_tree(tmp_path, record))) == 1


def test_a_missing_id_breaks(arm, tmp_path):
    record = {"rejected_scope": [{"reason": "no lever"}]}
    bad = arm(_tree(tmp_path, record))
    assert len(bad) == 1 and "without naming" in bad[0]


def test_an_empty_id_breaks(arm, tmp_path):
    record = {"rejected_scope": [{"id": "", "reason": "no lever"}]}
    assert len(arm(_tree(tmp_path, record))) == 1


def test_an_entry_that_is_not_a_record_breaks(arm, tmp_path):
    record = {"rejected_scope": ["perf-gate"]}
    bad = arm(_tree(tmp_path, record))
    assert len(bad) == 1 and "not a record" in bad[0]


def test_a_record_without_the_list_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, {"approved": "x"})) == []


def test_an_empty_list_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, {"rejected_scope": []})) == []


def test_a_value_that_is_not_a_list_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, {"rejected_scope": {"id": "x"}})) == []


def test_a_body_that_is_not_an_object_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, raw="[]")) == []


def test_a_body_that_is_not_json_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, raw="{not json")) == []


def test_a_tree_without_gates_reports_nothing(arm, tmp_path):
    assert arm(tmp_path) == []


def test_reading_twice_gives_the_same_answer(arm, tmp_path):
    root = _tree(tmp_path, _one(reason=""))
    assert arm(root) == arm(root)


def test_each_breaking_entry_is_reported(arm, tmp_path):
    record = {"rejected_scope": [
        {"id": "a"}, {"id": "a", "reason": "x"}, {"id": "", "reason": "y"},
    ]}
    assert len(arm(_tree(tmp_path, record))) == 3


def test_the_arm_reads_the_real_tree_clean(arm):
    assert arm(Path(__file__).resolve().parents[1]) == []
