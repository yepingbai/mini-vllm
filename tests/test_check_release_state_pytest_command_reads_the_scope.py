"""Tests for the arm that keeps a report's command on the scope it cites."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_pytest_command_reads_the_scope_it_cites_unbound"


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
    base = {
        "run_id": "111111",
        "scope_file": "/tmp/scope111111.txt",
        "command": "python -m pytest -q $(cat /tmp/scope111111.txt)",
    }
    base.update(kw)
    return base


def _tree(tmp_path: Path, run: str = "111111", report=None) -> Path:
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    if report is not None:
        (gate / "pytest.json").write_text(json.dumps(report), encoding="utf-8")
    return tmp_path


def test_a_command_that_reads_its_scope_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, report=_report())) == []


def test_the_command_may_take_the_scope_as_an_argument(arm, tmp_path):
    report = _report(scope_file="/tmp/s.txt",
                     command="python -m pytest -q -p no:cacheprovider /tmp/s.txt")
    assert arm(_tree(tmp_path, report=report)) == []


def test_only_the_base_name_has_to_appear(arm, tmp_path):
    report = _report(scope_file="/tmp/scope111111.txt",
                     command="python -m pytest -q $(cat scope111111.txt)")
    assert arm(_tree(tmp_path, report=report)) == []


def test_a_command_that_reads_another_scope_breaks(arm, tmp_path):
    report = _report(command="python -m pytest -q $(cat /tmp/scope222222.txt)")
    bad = arm(_tree(tmp_path, report=report))
    assert len(bad) == 1 and "111111" in bad[0]


def test_the_break_names_the_round_and_the_scope(arm, tmp_path):
    report = _report(command="python -m pytest -q $(cat /tmp/scope222222.txt)")
    bad = arm(_tree(tmp_path, report=report))[0]
    assert "gates/111111/pytest.json" in bad and "scope111111.txt" in bad


def test_a_command_that_says_nothing_ran_breaks(arm, tmp_path):
    report = _report(command="not run: no file changed this cycle")
    assert len(arm(_tree(tmp_path, report=report))) == 1


def test_a_directory_without_reports_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks").mkdir()
    assert arm(tmp_path) == []


def test_a_report_without_a_scope_is_skipped(arm, tmp_path):
    report = _report()
    del report["scope_file"]
    assert arm(_tree(tmp_path, report=report)) == []


def test_a_report_without_a_command_is_skipped(arm, tmp_path):
    report = _report()
    del report["command"]
    assert arm(_tree(tmp_path, report=report)) == []


def test_an_empty_scope_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, report=_report(scope_file="  "))) == []


def test_an_empty_command_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, report=_report(command="   "))) == []


def test_a_scope_that_is_not_a_string_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, report=_report(scope_file=None))) == []


def test_a_command_that_is_not_a_string_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, report=_report(command=["cat", "x"]))) == []


def test_two_bad_reports_are_both_reported(arm, tmp_path):
    root = _tree(tmp_path, run="111111",
                 report=_report(command="not run: nothing changed"))
    _tree(root, run="222222",
          report=_report(run_id="222222", scope_file="/tmp/scope222222.txt",
                         command="not run: nothing changed"))
    assert len(arm(root)) == 2


def test_the_two_not_run_rounds_are_grandfathered(arm, tmp_path):
    for run, scope in (("105130", "/tmp/scope103158.txt"), ("112445", "/tmp/scope110539.txt")):
        root = _tree(tmp_path / run, run=run,
                     report=_report(run_id=run, scope_file=scope,
                                    command="not run: no file changed this cycle"))
        assert arm(root) == []


def test_the_grandfather_set_is_the_scope_arm_s(arm, tmp_path):
    assert _module().PYTEST_SCOPE_GRANDFATHERED >= {"105130", "112445"}


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "    bad_pytest_command_reads_the_scope_it_cites = _pytest_command_reads_the_scope_it_cites_unbound(root)\n" in source
    assert "a pytest report's command does not read the scope it cites: " in source
    assert arm(_tree(tmp_path, report=_report())) == []
