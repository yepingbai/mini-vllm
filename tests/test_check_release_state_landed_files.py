"""Tests for the arm that keeps a decision's landed files inside the row's diff."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_landed_files_are_files_the_row_changed_unbound"
CARRIED = ["scripts/check_release_state.py", "tests/test_thing.py"]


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


def _decision(files=None):
    return {"run_id": "111111", "approved": {"id": "111111-p1", "landed": {"commit": "abc", "files": list(files or CARRIED[:1])}}}


def _tree(tmp_path: Path, run: str = "111111", row=None, decision=None) -> Path:
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    if row is not None:
        (ledger / f"{run}.json").write_text(json.dumps(row), encoding="utf-8")
    if decision is not None:
        (gate / "proposals_decision.json").write_text(json.dumps(decision), encoding="utf-8")
    return tmp_path


def test_a_landed_file_the_row_carries_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, row={"changed_files": CARRIED}, decision=_decision())) == []


def test_both_carried_files_are_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, row={"changed_files": CARRIED},
                     decision=_decision(CARRIED))) == []


def test_a_landed_file_the_row_lacks_breaks(arm, tmp_path):
    bad = arm(_tree(tmp_path, row={"changed_files": CARRIED}, decision=_decision(["extra.py"])))
    assert len(bad) == 1 and "111111" in bad[0]


def test_the_break_names_the_outside_file(arm, tmp_path):
    assert "extra.py" in arm(_tree(tmp_path, row={"changed_files": CARRIED},
                                   decision=_decision(["extra.py"])))[0]


def test_one_outside_file_among_carried_ones_breaks(arm, tmp_path):
    bad = arm(_tree(tmp_path, row={"changed_files": CARRIED},
                     decision=_decision(CARRIED + ["extra.py"])))
    assert len(bad) == 1 and "extra.py" in bad[0]


def test_a_round_without_a_row_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, decision=_decision(["extra.py"]))) == []


def test_a_row_without_a_diff_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row={"run_id": "111111"}, decision=_decision(["extra.py"]))) == []


def test_an_empty_row_diff_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row={"changed_files": []}, decision=_decision(["extra.py"]))) == []


def test_a_row_diff_of_non_strings_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row={"changed_files": [1, 2]}, decision=_decision(["extra.py"]))) == []


def test_a_decision_without_an_approval_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row={"changed_files": CARRIED},
                     decision={"run_id": "111111"})) == []


def test_a_decision_without_a_landed_block_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row={"changed_files": CARRIED},
                     decision={"approved": {"id": "111111-p1"}})) == []


def test_an_empty_landed_list_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row={"changed_files": CARRIED}, decision=_decision([]))) == []


def test_a_landed_list_of_non_strings_is_skipped(arm, tmp_path):
    doc = {"approved": {"landed": {"files": [1, 2]}}}
    assert arm(_tree(tmp_path, row={"changed_files": CARRIED}, decision=doc)) == []


def test_a_decision_that_is_not_an_object_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, row={"changed_files": CARRIED})
    gate = root / "benchmarks" / "results" / "gates" / "111111"
    (gate / "proposals_decision.json").write_text("null", encoding="utf-8")
    assert arm(root) == []


def test_a_tree_without_gates_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    (tmp_path / "benchmarks" / "ledger" / "111111.json").write_text(
        json.dumps({"changed_files": CARRIED}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_archive_holds_no_break(arm):
    assert arm(ROOT) == []


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_landed_files_are_files_the_row_changed = "
        "_landed_files_are_files_the_row_changed_unbound(root)\n"
    ) in source
    assert "an approval credits a file its row does not change: " in source
    assert arm(_tree(tmp_path, row={"changed_files": CARRIED}, decision=_decision())) == []
