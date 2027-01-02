"""Tests for the arm that keeps a round's branch the same on both records."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_verdict_branch_is_the_rows_unbound"
BRANCH = "bench-dev-improved-111111-agent1"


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


def _row(**kw):
    base = {
        "run_id": "111111",
        "gate_artifact": "benchmarks/results/gates/111111/no_gate.json",
        "branch": BRANCH,
    }
    base.update(kw)
    return base


def _verdict(**kw):
    base = {"branch": BRANCH}
    base.update(kw)
    return base


def _tree(tmp_path: Path, run: str = "111111", row=None, verdict=None) -> Path:
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    if row is not None:
        (ledger / f"{run}.json").write_text(json.dumps(row), encoding="utf-8")
    if verdict is not None:
        (gate / "no_gate.json").write_text(json.dumps(verdict), encoding="utf-8")
    return tmp_path


def test_the_same_branch_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(), verdict=_verdict())) == []


def test_a_prerelease_row_breaks(arm, tmp_path):
    root = _tree(tmp_path, row=_row(branch="prerelease"), verdict=_verdict())
    bad = arm(root)
    assert len(bad) == 1 and "111111" in bad[0]


def test_the_break_names_both_branches(arm, tmp_path):
    bad = arm(_tree(tmp_path, row=_row(branch="prerelease"), verdict=_verdict()))[0]
    assert "'prerelease'" in bad and BRANCH in bad


def test_surrounding_space_is_not_a_difference(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(branch=BRANCH + " "), verdict=_verdict())) == []


def test_a_directory_without_a_ledger_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks").mkdir()
    assert arm(tmp_path) == []


def test_a_row_without_a_pointer_is_skipped(arm, tmp_path):
    row = _row()
    del row["gate_artifact"]
    assert arm(_tree(tmp_path, row=row, verdict=_verdict(branch="prerelease"))) == []


def test_a_row_without_a_branch_is_skipped(arm, tmp_path):
    row = _row()
    del row["branch"]
    assert arm(_tree(tmp_path, row=row, verdict=_verdict(branch="prerelease"))) == []


def test_an_empty_row_branch_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(branch="  "), verdict=_verdict(branch="prerelease"))) == []


def test_a_row_branch_that_is_not_a_string_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(branch=3), verdict=_verdict(branch="prerelease"))) == []


def test_a_verdict_that_is_absent_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row())) == []


def test_a_verdict_without_a_branch_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(), verdict={"kind": "no_gate"})) == []


def test_an_empty_verdict_branch_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(), verdict=_verdict(branch=" "))) == []


def test_a_verdict_branch_that_is_not_a_string_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(), verdict=_verdict(branch=None))) == []


def test_two_disagreeing_rounds_are_both_reported(arm, tmp_path):
    root = _tree(tmp_path, run="111111", row=_row(branch="prerelease"), verdict=_verdict())
    _tree(root, run="222222", row=_row(run_id="222222", branch="prerelease",
                                       gate_artifact="benchmarks/results/gates/222222/no_gate.json"),
          verdict=_verdict())
    assert len(arm(root)) == 2


def test_the_hand_filed_rows_are_grandfathered(arm, tmp_path):
    for run in ("052241", "023003"):
        root = _tree(tmp_path / run, run=run,
                     row=_row(run_id=run, branch="prerelease",
                              gate_artifact=f"benchmarks/results/gates/{run}/no_gate.json"),
                     verdict=_verdict())
        assert arm(root) == []


def test_the_grandfather_set_holds_the_measured_drift(arm, tmp_path):
    assert _module().VERDICT_BRANCH_ECHO_GRANDFATHERED >= {"023003", "073003", "072002"}


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "    bad_verdict_branch_is_the_rows = _verdict_branch_is_the_rows_unbound(root)\n" in source
    assert "a round states two branches: " in source
    assert arm(_tree(tmp_path, row=_row(), verdict=_verdict())) == []
