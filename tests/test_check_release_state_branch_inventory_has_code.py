"""Tests for the arm that makes a branch's has-code flag the files it lists."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_branch_inventory_has_code_is_the_files_it_lists_unbound"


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


def _inventory(tmp_path: Path, run: str = "111111", **entry) -> Path:
    gates = tmp_path / "benchmarks" / "results" / "gates" / run
    gates.mkdir(parents=True, exist_ok=True)
    body = {"run_id": run, "branches": [dict(entry)]}
    (gates / "branch_inventory.json").write_text(json.dumps(body), encoding="utf-8")
    return tmp_path


def test_a_flag_true_over_a_listed_file_is_silent(arm, tmp_path):
    assert arm(_inventory(tmp_path, name="b1", has_code=True,
                          code_files=["scripts/a.py"])) == []


def test_a_flag_false_over_no_file_is_silent(arm, tmp_path):
    assert arm(_inventory(tmp_path, name="b1", has_code=False,
                          code_files=[])) == []


def test_a_flag_true_over_no_file_breaks(arm, tmp_path):
    assert len(arm(_inventory(tmp_path, name="b1", has_code=True,
                              code_files=[]))) == 1


def test_a_flag_false_over_a_listed_file_breaks(arm, tmp_path):
    assert len(arm(_inventory(tmp_path, name="b1", has_code=False,
                              code_files=["scripts/a.py"]))) == 1


def test_the_break_names_the_run(arm, tmp_path):
    assert "111111" in arm(_inventory(tmp_path, name="b1", has_code=True,
                                      code_files=[]))[0]


def test_the_break_names_the_branch(arm, tmp_path):
    assert "bench-dev-improved-x" in arm(
        _inventory(tmp_path, name="bench-dev-improved-x", has_code=True,
                   code_files=[]))[0]


def test_the_break_names_the_file_it_lists(arm, tmp_path):
    assert "branch_inventory.json" in arm(
        _inventory(tmp_path, name="b1", has_code=True, code_files=[]))[0]


def test_the_break_states_the_flag_it_read(arm, tmp_path):
    message = arm(_inventory(tmp_path, name="b1", has_code=True, code_files=[]))[0]
    assert "has_code=true" in message


def test_the_break_states_how_many_files_it_counted(arm, tmp_path):
    message = arm(_inventory(tmp_path, name="b1", has_code=False,
                             code_files=["a.py", "b.py", "c.py"]))[0]
    assert "3 code file(s)" in message


def test_an_entry_without_a_flag_is_skipped(arm, tmp_path):
    assert arm(_inventory(tmp_path, name="b1", code_files=[])) == []


def test_an_entry_without_files_is_skipped(arm, tmp_path):
    assert arm(_inventory(tmp_path, name="b1", has_code=True)) == []


def test_a_flag_that_is_an_integer_is_skipped(arm, tmp_path):
    assert arm(_inventory(tmp_path, name="b1", has_code=1, code_files=[])) == []


def test_a_file_list_that_is_a_count_is_skipped(arm, tmp_path):
    assert arm(_inventory(tmp_path, name="b1", has_code=True, code_files=3)) == []


def test_a_file_that_is_not_an_object_is_skipped(arm, tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "111111"
    gates.mkdir(parents=True)
    (gates / "branch_inventory.json").write_text("null", encoding="utf-8")
    assert arm(tmp_path) == []


def test_another_gate_file_is_not_read(arm, tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "111111"
    gates.mkdir(parents=True)
    body = {"branches": [{"name": "b1", "has_code": True, "code_files": []}]}
    (gates / "branch_triage.json").write_text(json.dumps(body), encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_archive_agrees_with_itself(arm):
    assert arm(ROOT) == []


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_branch_inventory_has_code_is_the_files_it_lists = "
        "_branch_inventory_has_code_is_the_files_it_lists_unbound(root)\n"
    ) in source
    assert "a branch inventory's has-code flag is not the code files it lists: " in source
    assert arm(_inventory(tmp_path, name="b1", has_code=False, code_files=[])) == []
