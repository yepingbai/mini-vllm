"""Tests for the run-head reader in ``check_release_state``.

The arm judged here is
``_run_head_is_the_same_head_in_the_runs_two_records_unbound``: the head a run's
decision record names must be the head its pytest record names, allowing the
abbreviation Git itself makes.
"""

import json
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

LONG = "6fde53560e5b09fd5f088b3b1c2637304945348c"
SHORT = "6fde5356"
OTHER = "41e87eb1e30150803233f4e4eab64cfb8c575eb5"


def _load_checker():
    spec = spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


checker = _load_checker()


def _write(root, relative, payload):
    target = Path(root) / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload), encoding="utf-8")
    return target


def _run(root, run="123456", decision=None, pytest=None):
    """File a gate archive holding only the two records under test."""
    if decision is not None:
        _write(root, f"benchmarks/results/gates/{run}/no_gate.json", decision)
    if pytest is not None:
        _write(root, f"benchmarks/results/gates/{run}/pytest.json", pytest)


def test_the_same_full_head_in_both_records_passes(tmp_path):
    _run(tmp_path, decision={"run_head": LONG}, pytest={"run_head": LONG})
    assert checker._run_head_is_the_same_head_in_the_runs_two_records_unbound(
        tmp_path
    ) == []


def test_the_pytest_record_may_abbreviate_the_head(tmp_path):
    _run(tmp_path, decision={"run_head": LONG}, pytest={"run_head": SHORT})
    assert checker._run_head_is_the_same_head_in_the_runs_two_records_unbound(
        tmp_path
    ) == []


def test_the_decision_record_may_abbreviate_the_head(tmp_path):
    _run(tmp_path, decision={"run_head": SHORT}, pytest={"run_head": LONG})
    assert checker._run_head_is_the_same_head_in_the_runs_two_records_unbound(
        tmp_path
    ) == []


def test_a_different_head_on_either_side_is_reported(tmp_path):
    _run(tmp_path, decision={"run_head": LONG}, pytest={"run_head": OTHER})
    bad = checker._run_head_is_the_same_head_in_the_runs_two_records_unbound(
        tmp_path
    )
    assert len(bad) == 1
    assert LONG in bad[0] and OTHER in bad[0]


def test_the_report_names_the_archive(tmp_path):
    _run(tmp_path, run="142500", decision={"run_head": LONG},
         pytest={"run_head": OTHER})
    bad = checker._run_head_is_the_same_head_in_the_runs_two_records_unbound(
        tmp_path
    )
    assert bad[0].startswith("gates/142500: ")


def test_an_archive_without_a_pytest_record_is_not_judged(tmp_path):
    _run(tmp_path, decision={"run_head": LONG}, pytest=None)
    assert checker._run_head_is_the_same_head_in_the_runs_two_records_unbound(
        tmp_path
    ) == []


def test_a_decision_record_without_a_head_is_not_judged(tmp_path):
    _run(tmp_path, decision={"decision": "rejected"}, pytest={"run_head": LONG})
    assert checker._run_head_is_the_same_head_in_the_runs_two_records_unbound(
        tmp_path
    ) == []


def test_a_pytest_record_without_a_head_is_not_judged(tmp_path):
    _run(tmp_path, decision={"run_head": LONG}, pytest={"passed": 13})
    assert checker._run_head_is_the_same_head_in_the_runs_two_records_unbound(
        tmp_path
    ) == []


def test_a_head_too_short_to_name_a_commit_is_not_judged(tmp_path):
    _run(tmp_path, decision={"run_head": "6fde53"}, pytest={"run_head": OTHER})
    assert checker._run_head_is_the_same_head_in_the_runs_two_records_unbound(
        tmp_path
    ) == []


def test_a_head_that_is_not_a_string_is_not_judged(tmp_path):
    _run(tmp_path, decision={"run_head": 1234567}, pytest={"run_head": OTHER})
    assert checker._run_head_is_the_same_head_in_the_runs_two_records_unbound(
        tmp_path
    ) == []


def test_a_nested_head_is_read_where_the_archives_write_it(tmp_path):
    _run(
        tmp_path,
        decision={"test_suite": {"run_head": LONG}},
        pytest={"published": {"run_head": SHORT}},
    )
    assert checker._run_head_is_the_same_head_in_the_runs_two_records_unbound(
        tmp_path
    ) == []


def test_a_whitespace_padded_head_is_the_head_it_states(tmp_path):
    _run(tmp_path, decision={"run_head": "  " + LONG + "\n"},
         pytest={"run_head": SHORT})
    assert checker._run_head_is_the_same_head_in_the_runs_two_records_unbound(
        tmp_path
    ) == []


def test_the_real_archive_still_passes():
    assert checker._run_head_is_the_same_head_in_the_runs_two_records_unbound(
        ROOT
    ) == []
