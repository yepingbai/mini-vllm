"""Tests for the filed-roll arm: a decision files each proposal once."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._a_decision_lists_each_filed_proposal_once_unbound

A = "054317-p1"
B = "054317-p2"


def write_decision(root: Path, run_id: str, filed: object) -> Path:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    path = gates / "proposals_decision.json"
    path.write_text(json.dumps({"filed": filed}), encoding="utf-8")
    return path


def test_a_roll_of_distinct_ids_is_silent(tmp_path: Path) -> None:
    write_decision(tmp_path, "054317", [A, B])
    assert arm(tmp_path) == []


def test_a_repeated_id_is_reported(tmp_path: Path) -> None:
    write_decision(tmp_path, "054317", [A, B, A])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert A in bad[0]
    assert "054317" in bad[0]


def test_one_report_per_repeated_id(tmp_path: Path) -> None:
    write_decision(tmp_path, "054317", [A, A, B, B])
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert any(A in b for b in bad)
    assert any(B in b for b in bad)


def test_an_id_repeated_three_times_is_reported_once(tmp_path: Path) -> None:
    write_decision(tmp_path, "054317", [A, A, A])
    assert len(arm(tmp_path)) == 1


def test_an_empty_roll_is_silent(tmp_path: Path) -> None:
    write_decision(tmp_path, "054317", [])
    assert arm(tmp_path) == []


def test_a_missing_roll_is_silent(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "054317"
    gates.mkdir(parents=True)
    (gates / "proposals_decision.json").write_text(json.dumps({}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_list_roll_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "054317", A)
    assert arm(tmp_path) == []


def test_a_non_text_entry_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "054317", [1, 1, 2])
    assert arm(tmp_path) == []


def test_a_non_object_decision_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "054317"
    gates.mkdir(parents=True)
    (gates / "proposals_decision.json").write_text("[1]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_gates_tree_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_every_decision_is_read(tmp_path: Path) -> None:
    write_decision(tmp_path, "054317", [A, B])
    write_decision(tmp_path, "051256", [A, B])
    assert arm(tmp_path) == []


def test_a_bad_decision_beside_a_good_one_is_reported_once(tmp_path: Path) -> None:
    write_decision(tmp_path, "054317", [A])
    write_decision(tmp_path, "051256", [A, A])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "051256" in bad[0]


def test_the_report_names_the_decision_file(tmp_path: Path) -> None:
    write_decision(tmp_path, "054317", [A, A])
    bad = arm(tmp_path)
    assert "proposals_decision.json" in bad[0]


def test_two_decisions_with_the_same_repeat_are_reported_separately(tmp_path: Path) -> None:
    write_decision(tmp_path, "054317", [A, A])
    write_decision(tmp_path, "051256", [A, A])
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert any("054317" in b for b in bad)
    assert any("051256" in b for b in bad)


def test_distinct_ids_across_decisions_are_silent(tmp_path: Path) -> None:
    write_decision(tmp_path, "051256", [A])
    write_decision(tmp_path, "054317", [B])
    assert arm(tmp_path) == []


def test_the_arm_is_wired_into_the_report(tmp_path: Path) -> None:
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    wire = "    bad_a_decision_lists_each_filed_proposal_once = _a_decision_lists_each_filed_proposal_once_unbound(root)\n"
    assert source.count(wire) == 1
    assert (
        "not bad_a_decision_lists_each_filed_proposal_once, "
        '"a decision\'s filed roll names the same proposal id twice'
    ) in source


def test_the_arm_reads_the_filed_key(tmp_path: Path) -> None:
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert 'doc.get("filed")' in source


def test_a_repeat_beside_a_non_text_entry_is_still_reported(tmp_path: Path) -> None:
    write_decision(tmp_path, "054317", [A, 7, A])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert A in bad[0]
