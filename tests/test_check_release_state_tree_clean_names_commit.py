"""Arm 594: a suite that says the tree was clean names the commit it was clean at."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

CHECKER = Path(__file__).resolve().parents[1] / "scripts/check_release_state.py"
SHA = "451a3a4a357083fca450666fff0ec92fe5b84663"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location("checker_under_test", CHECKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def arm(checked):
    return checked._a_suite_that_says_the_tree_was_clean_names_the_commit_unbound


def _tree(tmp_path: Path, run="000001", **suite):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "no_gate.json").write_text(json.dumps({"test_suite": suite}), encoding="utf-8")
    return tmp_path


def test_a_clean_run_with_a_full_sha_passes(arm, tmp_path):
    assert arm(_tree(tmp_path, tree_clean_when_run=True, head=SHA)) == []


def test_a_full_sha_may_begin_with_a_digit(arm, tmp_path):
    assert arm(_tree(tmp_path, tree_clean_when_run=True, head="0123456789" * 4)) == []


def test_a_clean_run_without_a_head_breaks(arm, tmp_path):
    bad = arm(_tree(tmp_path, tree_clean_when_run=True))
    assert len(bad) == 1
    assert "cannot be named" in bad[0]


def test_a_short_head_breaks(arm, tmp_path):
    bad = arm(_tree(tmp_path, tree_clean_when_run=True, head="451a3a4a3"))
    assert len(bad) == 1 and "451a3a4a3" in bad[0]


def test_a_head_that_is_not_a_string_breaks(arm, tmp_path):
    assert len(arm(_tree(tmp_path, tree_clean_when_run=True, head=451))) == 1


def test_a_head_with_uppercase_breaks(arm, tmp_path):
    assert len(arm(_tree(tmp_path, tree_clean_when_run=True, head=SHA.upper()))) == 1


def test_a_head_with_a_non_hex_letter_breaks(arm, tmp_path):
    assert len(arm(_tree(tmp_path, tree_clean_when_run=True, head="g" * 40))) == 1


def test_the_break_names_the_run_and_file(arm, tmp_path):
    root = _tree(tmp_path, tree_clean_when_run=True)
    assert "gates/000001/no_gate.json" in arm(root)[0]


def test_a_flag_that_is_not_a_bool_breaks(arm, tmp_path):
    bad = arm(_tree(tmp_path, tree_clean_when_run="yes", head=SHA))
    assert len(bad) == 1 and "not a bool" in bad[0]


def test_a_false_flag_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, tree_clean_when_run=False, head="451a3a4a3")) == []


def test_a_receipt_without_the_flag_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, head="451a3a4a3")) == []


def test_a_suite_that_is_not_an_object_is_not_judged(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text(json.dumps({"test_suite": []}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_body_that_is_not_an_object_is_not_judged(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_body_that_is_not_json_is_not_judged(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_every_breaking_receipt_is_reported(arm, tmp_path):
    _tree(tmp_path, run="000001", tree_clean_when_run=True)
    root = _tree(tmp_path, run="000002", tree_clean_when_run=True, head="deadbeef")
    assert len(arm(root)) == 2


def test_a_clean_receipt_beside_a_breaking_one_is_not_reported(arm, tmp_path):
    _tree(tmp_path, run="000002", tree_clean_when_run=True, head=SHA)
    root = _tree(tmp_path, run="000001", tree_clean_when_run=True)
    bad = arm(root)
    assert len(bad) == 1 and "gates/000001/" in bad[0]


def test_a_tree_without_gates_reports_nothing(arm, tmp_path):
    assert arm(tmp_path) == []


def test_the_arm_reads_the_real_tree_clean(arm):
    assert arm(Path(__file__).resolve().parents[1]) == []
