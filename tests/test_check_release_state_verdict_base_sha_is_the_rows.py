"""Tests for the arm that keeps a round's base commit the same on both records."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_verdict_base_sha_is_the_rows_unbound"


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


SHA = "a" * 40
OTHER = "b" * 40


def _row(**kw):
    base = {
        "run_id": "111111",
        "gate_artifact": "benchmarks/results/gates/111111/no_gate.json",
        "base_sha": SHA,
    }
    base.update(kw)
    return base


def _verdict(**kw):
    base = {"base_sha": SHA}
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


def test_the_same_base_commit_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(), verdict=_verdict())) == []


def test_a_short_sha_on_the_row_breaks(arm, tmp_path):
    root = _tree(tmp_path, row=_row(base_sha="aaaaaaa"), verdict=_verdict())
    assert len(arm(root)) == 1


def test_a_different_commit_breaks(arm, tmp_path):
    root = _tree(tmp_path, row=_row(base_sha=OTHER), verdict=_verdict())
    bad = arm(root)
    assert len(bad) == 1 and "111111" in bad[0]


def test_the_break_names_both_commits(arm, tmp_path):
    bad = arm(_tree(tmp_path, row=_row(base_sha=OTHER), verdict=_verdict()))[0]
    assert "b" * 12 in bad and "a" * 12 in bad


def test_the_break_names_the_round_directory(arm, tmp_path):
    bad = arm(_tree(tmp_path, row=_row(base_sha=OTHER), verdict=_verdict()))[0]
    assert bad.startswith("111111:")


def test_surrounding_space_is_not_a_difference(arm, tmp_path):
    root = _tree(tmp_path, row=_row(base_sha=SHA + " "), verdict=_verdict())
    assert arm(root) == []


def test_a_directory_without_a_ledger_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks").mkdir()
    assert arm(tmp_path) == []


def test_a_row_without_a_pointer_is_skipped(arm, tmp_path):
    row = _row()
    del row["gate_artifact"]
    assert arm(_tree(tmp_path, row=row, verdict=_verdict(base_sha=OTHER))) == []


def test_a_row_without_a_base_sha_is_skipped(arm, tmp_path):
    row = _row()
    del row["base_sha"]
    assert arm(_tree(tmp_path, row=row, verdict=_verdict(base_sha=OTHER))) == []


def test_an_empty_row_sha_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(base_sha="  "), verdict=_verdict(base_sha=OTHER))) == []


def test_a_row_sha_that_is_not_a_string_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(base_sha=7), verdict=_verdict(base_sha=OTHER))) == []


def test_a_verdict_that_is_absent_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row())) == []


def test_a_verdict_without_a_base_sha_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(), verdict={"kind": "no_gate"})) == []


def test_an_empty_verdict_sha_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(), verdict=_verdict(base_sha=""))) == []


def test_a_verdict_sha_that_is_not_a_string_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(), verdict=_verdict(base_sha=None))) == []


def test_two_disagreeing_rounds_are_both_reported(arm, tmp_path):
    root = _tree(tmp_path, run="111111", row=_row(base_sha=OTHER), verdict=_verdict())
    _tree(root, run="222222", row=_row(run_id="222222",
                                       gate_artifact="benchmarks/results/gates/222222/no_gate.json",
                                       base_sha=OTHER),
          verdict=_verdict())
    assert len(arm(root)) == 2


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "    bad_verdict_base_sha_is_the_rows = _verdict_base_sha_is_the_rows_unbound(root)\n" in source
    assert "a round states two base commits: " in source
    assert arm(_tree(tmp_path, row=_row(), verdict=_verdict())) == []
