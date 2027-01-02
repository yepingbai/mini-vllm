"""Tests for the arm that puts a branch's code files inside its touched files."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_branch_inventory_code_files_are_among_the_files_it_lists_unbound"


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


def test_code_inside_the_touched_files_is_silent(arm, tmp_path):
    assert arm(_inventory(tmp_path, name="b1",
                          unlanded_files=["mini_vllm/a.py", "tests/test_a.py"],
                          code_files=["mini_vllm/a.py"])) == []


def test_equal_lists_are_silent(arm, tmp_path):
    assert arm(_inventory(tmp_path, name="b1",
                          unlanded_files=["mini_vllm/a.py"],
                          code_files=["mini_vllm/a.py"])) == []


def test_no_code_over_touched_files_is_silent(arm, tmp_path):
    assert arm(_inventory(tmp_path, name="b1",
                          unlanded_files=["docs/x.md"], code_files=[])) == []


def test_a_code_file_outside_the_touched_files_breaks(arm, tmp_path):
    assert len(arm(_inventory(tmp_path, name="b1",
                              unlanded_files=["docs/x.md"],
                              code_files=["mini_vllm/a.py"]))) == 1


def test_a_code_file_matching_by_prefix_only_breaks(arm, tmp_path):
    assert len(arm(_inventory(tmp_path, name="b1",
                              unlanded_files=["mini_vllm/a.py.bak"],
                              code_files=["mini_vllm/a.py"]))) == 1


def test_the_break_names_the_run(arm, tmp_path):
    assert "111111" in arm(_inventory(tmp_path, name="b1", unlanded_files=[],
                                      code_files=["a.py"]))[0]


def test_the_break_names_the_branch(arm, tmp_path):
    message = arm(_inventory(tmp_path, name="bench-dev-improved-x",
                             unlanded_files=[], code_files=["a.py"]))[0]
    assert "bench-dev-improved-x" in message


def test_the_break_names_the_stray_file(arm, tmp_path):
    message = arm(_inventory(tmp_path, name="b1", unlanded_files=["b.py"],
                             code_files=["a.py"]))[0]
    assert "'a.py'" in message


def test_the_break_states_how_many_files_it_compared(arm, tmp_path):
    message = arm(_inventory(tmp_path, name="b1", unlanded_files=["b.py", "c.py"],
                             code_files=["a.py"]))[0]
    assert "2 touched file(s)" in message


def test_an_entry_without_code_files_is_skipped(arm, tmp_path):
    assert arm(_inventory(tmp_path, name="b1", unlanded_files=["a.py"])) == []


def test_an_entry_without_touched_files_is_skipped(arm, tmp_path):
    assert arm(_inventory(tmp_path, name="b1", code_files=["a.py"])) == []


def test_touched_files_that_are_a_count_are_skipped(arm, tmp_path):
    assert arm(_inventory(tmp_path, name="b1", unlanded_files=3,
                          code_files=["a.py"])) == []


def test_code_files_that_are_a_count_are_skipped(arm, tmp_path):
    assert arm(_inventory(tmp_path, name="b1", unlanded_files=["a.py"],
                          code_files=1)) == []


def test_a_file_that_is_not_an_object_is_skipped(arm, tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "111111"
    gates.mkdir(parents=True)
    (gates / "branch_inventory.json").write_text("null", encoding="utf-8")
    assert arm(tmp_path) == []


def test_another_gate_file_is_not_read(arm, tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "111111"
    gates.mkdir(parents=True)
    body = {"branches": [{"name": "b1", "unlanded_files": [],
                          "code_files": ["a.py"]}]}
    (gates / "branch_triage.json").write_text(json.dumps(body), encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_archive_agrees_with_itself(arm):
    assert arm(ROOT) == []


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_branch_inventory_code_files_are_among_the_files_it_lists = "
        "_branch_inventory_code_files_are_among_the_files_it_lists_unbound(root)\n"
    ) in source
    assert "a branch inventory names code files its commits never touch: " in source
    assert arm(_inventory(tmp_path, name="b1", unlanded_files=["a.py"],
                          code_files=["a.py"])) == []
