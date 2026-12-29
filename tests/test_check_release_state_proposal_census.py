"""Arm 606: a proposal census counts its own gaps."""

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
    return checked._a_proposal_census_counts_its_own_gaps_unbound


def _record(tmp_path: Path, payload, run="000001", name="proposals_decision.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def test_a_full_census_passes(arm, tmp_path):
    assert arm(_record(tmp_path, {"census": {"required": 8, "filed": 8, "missing": []}})) == []


def test_a_census_with_one_gap_passes(arm, tmp_path):
    payload = {"census": {"required": 8, "filed": 7, "missing": ["laneE"]}}
    assert arm(_record(tmp_path, payload)) == []


def test_a_census_with_two_gaps_passes(arm, tmp_path):
    payload = {"required": 8, "filed": 6, "missing": ["a", "b"]}
    assert arm(_record(tmp_path, payload)) == []


def test_a_full_count_that_still_names_a_gap_breaks(arm, tmp_path):
    payload = {"census": {"required": 8, "filed": 8, "missing": ["laneE"]}}
    bad = arm(_record(tmp_path, payload))
    assert len(bad) == 1
    assert "requires 8 but filed 8 and names 1 missing" in bad[0]


def test_a_short_count_with_no_gaps_breaks(arm, tmp_path):
    payload = {"census": {"required": 8, "filed": 6, "missing": []}}
    bad = arm(_record(tmp_path, payload))
    assert len(bad) == 1


def test_one_gap_beside_a_full_count_breaks(arm, tmp_path):
    payload = {"census": {"required": 4, "filed": 3, "missing": []}}
    assert len(arm(_record(tmp_path, payload))) == 1


def test_the_message_names_the_file(arm, tmp_path):
    payload = {"census": {"required": 2, "filed": 2, "missing": ["x"]}}
    bad = arm(_record(tmp_path, payload, run="121212"))
    assert "121212/proposals_decision.json" in bad[0]


def test_a_nested_census_is_judged(arm, tmp_path):
    payload = {"proposals_record": {"census": {"required": 3, "filed": 3, "missing": ["z"]}}}
    bad = arm(_record(tmp_path, payload))
    assert len(bad) == 1
    assert "proposals_record/census" in bad[0]


def test_a_census_inside_a_list_is_judged(arm, tmp_path):
    payload = {"census": [{"required": 2, "filed": 2, "missing": ["q"]}]}
    assert len(arm(_record(tmp_path, payload))) == 1


def test_a_census_without_missing_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, {"census": {"required": 8, "filed": 3}})) == []


def test_a_census_without_filed_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, {"census": {"required": 8, "missing": []}})) == []


def test_a_word_count_is_not_judged(arm, tmp_path):
    payload = {"census": {"required": "eight", "filed": 8, "missing": []}}
    assert arm(_record(tmp_path, payload)) == []


def test_a_null_count_is_not_judged(arm, tmp_path):
    payload = {"census": {"required": None, "filed": 8, "missing": []}}
    assert arm(_record(tmp_path, payload)) == []


def test_a_boolean_count_is_not_judged(arm, tmp_path):
    payload = {"census": {"required": True, "filed": 1, "missing": []}}
    assert arm(_record(tmp_path, payload)) == []


def test_a_missing_field_that_is_not_a_list_is_not_judged(arm, tmp_path):
    payload = {"census": {"required": 8, "filed": 8, "missing": "none"}}
    assert arm(_record(tmp_path, payload)) == []


def test_a_tree_without_gates_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_two_censuses_report_two_breaks(arm, tmp_path):
    payload = {"a": {"required": 2, "filed": 2, "missing": ["x"]},
               "b": {"required": 5, "filed": 1, "missing": []}}
    assert len(arm(_record(tmp_path, payload))) == 2


def test_the_arm_is_named_in_the_report(arm):
    source = CHECKER.read_text(encoding="utf-8")
    assert "bad_a_proposal_census_counts_its_own_gaps," in source
    assert arm.__name__.endswith("_unbound")
