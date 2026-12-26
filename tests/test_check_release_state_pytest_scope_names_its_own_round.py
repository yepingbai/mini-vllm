"""Tests for the arm that keeps a pytest report on its own round's scope."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_pytest_scope_names_its_own_round_unbound"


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


def _report(**kw):
    base = {"run_id": "111111", "scope_file": "/tmp/scope111111.txt", "files": 311}
    base.update(kw)
    return base


def _tree(tmp_path: Path, run: str = "111111", report=None) -> Path:
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    if report is not None:
        (gate / "pytest.json").write_text(json.dumps(report), encoding="utf-8")
    return tmp_path


def test_a_scope_named_for_its_round_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, report=_report())) == []


def test_the_id_may_sit_anywhere_in_the_base_name(arm, tmp_path):
    assert arm(_tree(tmp_path, report=_report(scope_file="/tmp/pre-111111-post.txt"))) == []


def test_the_directory_does_not_matter(arm, tmp_path):
    assert arm(_tree(tmp_path, report=_report(scope_file="/var/tmp/x/scope111111.txt"))) == []


def test_another_round_s_scope_breaks(arm, tmp_path):
    root = _tree(tmp_path, report=_report(scope_file="/tmp/scope222222.txt"))
    bad = arm(root)
    assert len(bad) == 1 and "111111" in bad[0]


def test_the_break_names_the_round_and_the_scope(arm, tmp_path):
    bad = arm(_tree(tmp_path, report=_report(scope_file="/tmp/scope222222.txt")))[0]
    assert "gates/111111/pytest.json" in bad and "scope222222.txt" in bad


def test_a_directory_without_pytest_reports_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks").mkdir()
    assert arm(tmp_path) == []


def test_a_report_without_a_scope_is_skipped(arm, tmp_path):
    report = _report()
    del report["scope_file"]
    assert arm(_tree(tmp_path, report=report)) == []


def test_an_empty_scope_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, report=_report(scope_file="  "))) == []


def test_a_scope_that_is_not_a_string_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, report=_report(scope_file=["/tmp/scope222222.txt"]))) == []


def test_a_report_without_a_run_id_is_skipped(arm, tmp_path):
    report = _report(scope_file="/tmp/scope222222.txt")
    del report["run_id"]
    assert arm(_tree(tmp_path, report=report)) == []


def test_an_empty_run_id_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, report=_report(run_id=" "))) == []


def test_two_bad_reports_are_both_reported(arm, tmp_path):
    root = _tree(tmp_path, run="111111", report=_report(scope_file="/tmp/scope222222.txt"))
    _tree(root, run="333333", report=_report(run_id="333333", scope_file="/tmp/scope222222.txt"))
    assert len(arm(root)) == 2


def test_the_two_silent_no_run_rounds_are_grandfathered(arm, tmp_path):
    for run in ("105130", "112445"):
        root = _tree(tmp_path / run, run=run,
                     report=_report(run_id=run, scope_file="/tmp/scope103158.txt"))
        assert arm(root) == []


def test_the_grandfather_set_is_the_scope_arm_s(arm, tmp_path):
    assert _module().PYTEST_SCOPE_GRANDFATHERED >= {"105130", "112445"}


def test_a_report_whose_scope_is_a_bare_name_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, report=_report(scope_file="scope111111.txt"))) == []


def test_a_report_that_files_no_scope_but_ran_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, report={"run_id": "111111", "passed": 4882})) == []


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "    bad_pytest_scope_names_its_own_round = _pytest_scope_names_its_own_round_unbound(root)\n" in source
    assert "a pytest report cites another round's scope: " in source
    assert arm(_tree(tmp_path, report=_report())) == []
