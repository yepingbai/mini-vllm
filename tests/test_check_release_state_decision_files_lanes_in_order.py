"""Tests for the decision-order arm: the ruling keeps the lanes' filing order."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._a_decision_files_the_lanes_in_the_order_they_handed_them_over_unbound


def write_round(root: Path, run_id: str, ids: list, filed: list | None) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "proposals.json").write_text(
        json.dumps({"proposals": [{"id": i} for i in ids]}), encoding="utf-8"
    )
    decision = {"schema_version": 1}
    if filed is not None:
        decision["filed"] = filed
    (gates / "proposals_decision.json").write_text(json.dumps(decision), encoding="utf-8")


def test_the_same_order_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "080336", ["080336-p1", "080336-p2"], ["080336-p1", "080336-p2"])
    assert arm(tmp_path) == []


def test_a_reordered_list_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "080336", ["080336-p1", "080336-p2"], ["080336-p2", "080336-p1"])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "080336" in bad[0]


def test_the_message_names_the_round_the_lanes_came_from(tmp_path: Path) -> None:
    write_round(tmp_path, "080336", ["a", "b", "c"], ["c", "a", "b"])
    assert "gates/080336/proposals_decision.json" in arm(tmp_path)[0]


def test_a_different_id_set_is_not_judged(tmp_path: Path) -> None:
    write_round(tmp_path, "080336", ["080336-p1", "080336-p2"], ["w1", "w2"])
    assert arm(tmp_path) == []


def test_a_missing_entry_is_not_judged(tmp_path: Path) -> None:
    write_round(tmp_path, "080336", ["080336-p1", "080336-p2"], ["080336-p1"])
    assert arm(tmp_path) == []


def test_a_missing_decision_list_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "080336", ["080336-p1"], None)
    assert arm(tmp_path) == []


def test_an_empty_decision_list_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "080336", ["080336-p1"], [])
    assert arm(tmp_path) == []


def test_a_non_string_entry_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "080336", ["080336-p1", "080336-p2"], ["080336-p2", 7])
    assert arm(tmp_path) == []


def test_a_missing_proposals_file_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "080336"
    gates.mkdir(parents=True)
    (gates / "proposals_decision.json").write_text(
        json.dumps({"filed": ["080336-p1"]}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_round_with_no_proposals_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "080336", [], ["080336-p1"])
    assert arm(tmp_path) == []


def test_a_missing_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_decision_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "080336"
    gates.mkdir(parents=True)
    (gates / "proposals_decision.json").write_text("[1]", encoding="utf-8")
    (gates / "proposals.json").write_text(json.dumps({"proposals": [{"id": "a"}]}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_grandfathered_round_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "171344", ["a", "b"], ["b", "a"])
    assert arm(tmp_path) == []


def test_every_reordered_round_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "080336", ["a", "b"], ["b", "a"])
    write_round(tmp_path, "080337", ["c", "d"], ["d", "c"])
    assert len(arm(tmp_path)) == 2


def test_a_round_in_order_beside_a_broken_one_stays_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "080336", ["a", "b"], ["a", "b"])
    write_round(tmp_path, "080337", ["c", "d"], ["d", "c"])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "080337" in bad[0]
    assert "080336" not in bad[0]


def test_proposal_entries_that_are_not_objects_are_ignored(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "080336"
    gates.mkdir(parents=True)
    (gates / "proposals.json").write_text(
        json.dumps({"proposals": [{"id": "a"}, "junk", {"id": "b"}]}), encoding="utf-8"
    )
    (gates / "proposals_decision.json").write_text(
        json.dumps({"filed": ["b", "a"]}), encoding="utf-8"
    )
    assert len(arm(tmp_path)) == 1


def test_an_id_without_a_name_is_ignored_beside_named_ones(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "080336"
    gates.mkdir(parents=True)
    (gates / "proposals.json").write_text(
        json.dumps({"proposals": [{"id": "a"}, {"id": None}, {"id": "b"}]}), encoding="utf-8"
    )
    (gates / "proposals_decision.json").write_text(
        json.dumps({"filed": ["a", "b"]}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_an_unparseable_proposals_file_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "080336"
    gates.mkdir(parents=True)
    (gates / "proposals.json").write_text("{not json", encoding="utf-8")
    (gates / "proposals_decision.json").write_text(
        json.dumps({"filed": ["a"]}), encoding="utf-8"
    )
    assert arm(tmp_path) == []
