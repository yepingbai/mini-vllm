"""Arm 593: a decision that says it preceded B1 names clocks that agree."""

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
    return checked._a_decision_declared_to_precede_b1_is_not_later_unbound


def _tree(tmp_path: Path, run="000001", **fields):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals_decision.json").write_text(
        json.dumps(fields), encoding="utf-8"
    )
    return tmp_path


def test_a_decision_before_b1_passes(arm, tmp_path):
    root = _tree(tmp_path, decision_precedes_b1=True, decided_clock="04:12:34", b1_clock="04:16:03")
    assert arm(root) == []


def test_a_decision_on_the_same_clock_passes(arm, tmp_path):
    root = _tree(tmp_path, decision_precedes_b1=True, decided_clock="04:12:34", b1_clock="04:12:34")
    assert arm(root) == []


def test_a_decision_in_the_same_minute_passes(arm, tmp_path):
    root = _tree(tmp_path, decision_precedes_b1=True, decided_clock="04:12", b1_clock="04:12:05")
    assert arm(root) == []


def test_a_decision_later_than_b1_breaks(arm, tmp_path):
    root = _tree(tmp_path, decision_precedes_b1=True, decided_clock="04:20:00", b1_clock="04:16:03")
    bad = arm(root)
    assert len(bad) == 1
    assert "later than the B1 clock" in bad[0]


def test_the_break_names_both_clocks(arm, tmp_path):
    root = _tree(tmp_path, decision_precedes_b1=True, decided_clock="04:20:00", b1_clock="04:16:03")
    assert "04:20:00" in arm(root)[0] and "04:16:03" in arm(root)[0]


def test_the_break_names_the_run_and_file(arm, tmp_path):
    root = _tree(tmp_path, decision_precedes_b1=True, decided_clock="04:20:00", b1_clock="04:16:03")
    assert "gates/000001/proposals_decision.json" in arm(root)[0]


def test_every_later_record_is_reported(arm, tmp_path):
    _tree(tmp_path, run="000001", decision_precedes_b1=True, decided_clock="04:20:00", b1_clock="04:16:03")
    root = _tree(tmp_path, run="000002", decision_precedes_b1=True, decided_clock="05:00:00", b1_clock="04:59:00")
    assert len(arm(root)) == 2


def test_a_true_without_the_b1_clock_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, decision_precedes_b1=True, decided_clock="04:20:00")) == []


def test_a_true_without_the_decided_clock_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, decision_precedes_b1=True, b1_clock="04:16:03")) == []


def test_a_record_without_the_flag_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, decided_clock="04:20:00", b1_clock="04:16:03")) == []


def test_a_flag_that_is_not_a_bool_breaks(arm, tmp_path):
    bad = arm(_tree(tmp_path, decision_precedes_b1="yes", decided_clock="04:20:00", b1_clock="04:16:03"))
    assert len(bad) == 1 and "not a bool" in bad[0]


def test_a_false_with_a_note_passes(arm, tmp_path):
    root = _tree(tmp_path, decision_precedes_b1=False, decision_precedes_b1_note="the file landed 16 s after B1")
    assert arm(root) == []


def test_a_false_without_a_note_breaks(arm, tmp_path):
    bad = arm(_tree(tmp_path, decision_precedes_b1=False))
    assert len(bad) == 1 and "never says how the ordering came about" in bad[0]


def test_a_false_with_a_blank_note_breaks(arm, tmp_path):
    assert len(arm(_tree(tmp_path, decision_precedes_b1=False, decision_precedes_b1_note="   "))) == 1


def test_a_clock_that_is_not_a_clock_string_is_not_judged(arm, tmp_path):
    root = _tree(tmp_path, decision_precedes_b1=True, decided_clock="quarter past four", b1_clock="04:16:03")
    assert arm(root) == []


def test_a_body_that_is_not_an_object_is_not_judged(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True)
    (gate / "proposals_decision.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_tree_without_gates_reports_nothing(arm, tmp_path):
    assert arm(tmp_path) == []


def test_the_arm_reads_the_real_tree_clean(arm):
    assert arm(Path(__file__).resolve().parents[1]) == []
