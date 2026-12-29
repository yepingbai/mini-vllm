"""Arm 609: a branch triage group counts the branches it lists."""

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
    return checked._a_branch_triage_group_count_is_its_branches_unbound


def _record(tmp_path: Path, payload, run="000001"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "branch_triage.json").write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def _group(n=2):
    return {
        "n_branches": n,
        "branches": [f"bench-dev-improved-00000{i}-agent1" for i in range(n)],
        "run_ids": [f"00000{i}" for i in range(n)],
    }


def test_a_group_of_two_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _group(2))) == []


def test_a_group_of_seven_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _group(7))) == []


def test_a_count_above_the_names_breaks(arm, tmp_path):
    payload = _group(2)
    payload["n_branches"] = 3
    bad = arm(_record(tmp_path, payload))
    assert len(bad) == 1
    assert "states 3 branches beside 2 names and 2 run ids" in bad[0]


def test_a_count_below_the_names_breaks(arm, tmp_path):
    payload = _group(3)
    payload["n_branches"] = 2
    assert len(arm(_record(tmp_path, payload))) == 1


def test_a_short_run_id_list_breaks(arm, tmp_path):
    payload = _group(2)
    payload["run_ids"] = ["000000"]
    assert len(arm(_record(tmp_path, payload))) == 1


def test_a_long_run_id_list_breaks(arm, tmp_path):
    payload = _group(1)
    payload["run_ids"] = ["000000", "000001"]
    assert len(arm(_record(tmp_path, payload))) == 1


def test_a_nested_group_is_judged(arm, tmp_path):
    payload = {"groups": [_group(2)]}
    payload["groups"][0]["n_branches"] = 5
    bad = arm(_record(tmp_path, payload))
    assert len(bad) == 1
    assert "groups/0" in bad[0]


def test_a_group_inside_a_dict_is_judged(arm, tmp_path):
    payload = {"by_signature": {"engine": _group(2)}}
    payload["by_signature"]["engine"]["n_branches"] = 9
    assert len(arm(_record(tmp_path, payload))) == 1


def test_a_top_level_total_without_run_ids_is_not_judged(arm, tmp_path):
    payload = {"n_branches": 356, "branches": ["a", "b"]}
    assert arm(_record(tmp_path, payload)) == []


def test_a_group_without_names_is_not_judged(arm, tmp_path):
    payload = {"n_branches": 2, "run_ids": ["a", "b"]}
    assert arm(_record(tmp_path, payload)) == []


def test_a_group_without_run_ids_is_not_judged(arm, tmp_path):
    payload = {"n_branches": 2, "branches": ["a", "b"]}
    assert arm(_record(tmp_path, payload)) == []


def test_a_word_count_is_not_judged(arm, tmp_path):
    payload = _group(2)
    payload["n_branches"] = "two"
    assert arm(_record(tmp_path, payload)) == []


def test_a_null_count_is_not_judged(arm, tmp_path):
    payload = _group(2)
    payload["n_branches"] = None
    assert arm(_record(tmp_path, payload)) == []


def test_a_boolean_count_is_not_judged(arm, tmp_path):
    payload = _group(1)
    payload["n_branches"] = True
    assert arm(_record(tmp_path, payload)) == []


def test_a_tree_without_gates_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_two_bad_groups_report_two_breaks(arm, tmp_path):
    payload = {"a": dict(_group(2), n_branches=4), "b": dict(_group(2), run_ids=[])}
    assert len(arm(_record(tmp_path, payload))) == 2


def test_one_good_group_and_one_bad_group_report_one_break(arm, tmp_path):
    payload = {"a": _group(2), "b": dict(_group(2), n_branches=4)}
    assert len(arm(_record(tmp_path, payload))) == 1


def test_the_arm_is_named_in_the_report(arm):
    source = CHECKER.read_text(encoding="utf-8")
    assert "bad_a_branch_triage_group_count_is_its_branches," in source
    assert arm.__name__.endswith("_unbound")
