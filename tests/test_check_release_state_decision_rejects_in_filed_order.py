"""Tests for the rejection-order arm: rejected ids follow the filing's order."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._a_decision_rejects_in_the_order_the_lanes_filed_unbound


def write_decision(root: Path, run_id: str, filed: object, rejected: object) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    doc: dict = {"schema_version": 1}
    if filed is not None:
        doc["filed"] = filed
    if rejected is not None:
        doc["rejected"] = rejected
    (gates / "proposals_decision.json").write_text(json.dumps(doc), encoding="utf-8")


def test_rejections_in_filing_order_are_silent(tmp_path: Path) -> None:
    write_decision(tmp_path, "084025", ["a", "b", "c"], [{"id": "a"}, {"id": "c"}])
    assert arm(tmp_path) == []


def test_a_swapped_pair_is_reported(tmp_path: Path) -> None:
    write_decision(tmp_path, "084025", ["a", "b", "c"], [{"id": "c"}, {"id": "a"}])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "084025" in bad[0]


def test_the_message_names_the_ids_and_the_filing(tmp_path: Path) -> None:
    write_decision(tmp_path, "084025", ["a", "b"], [{"id": "b"}, {"id": "a"}])
    message = arm(tmp_path)[0]
    assert "gates/084025/proposals_decision.json" in message
    assert "['b', 'a']" in message
    assert "['a', 'b']" in message


def test_a_single_rejection_is_silent(tmp_path: Path) -> None:
    write_decision(tmp_path, "084025", ["a", "b"], [{"id": "b"}])
    assert arm(tmp_path) == []


def test_an_empty_rejected_list_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "084025", ["a", "b"], [])
    assert arm(tmp_path) == []


def test_a_missing_rejected_list_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "084025", ["a", "b"], None)
    assert arm(tmp_path) == []


def test_a_missing_filed_list_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "084025", None, [{"id": "a"}])
    assert arm(tmp_path) == []


def test_an_unfiled_rejected_id_is_not_judged(tmp_path: Path) -> None:
    write_decision(tmp_path, "084025", ["a", "b"], [{"id": "z"}, {"id": "a"}])
    assert arm(tmp_path) == []


def test_a_rejected_entry_without_an_id_is_ignored(tmp_path: Path) -> None:
    write_decision(tmp_path, "084025", ["a", "b"], [{"reason": "no"}, {"id": "a"}])
    assert arm(tmp_path) == []


def test_a_rejected_entry_that_is_not_an_object_is_ignored(tmp_path: Path) -> None:
    write_decision(tmp_path, "084025", ["a", "b"], ["a", {"id": "b"}])
    assert arm(tmp_path) == []


def test_a_non_string_filed_entry_is_ignored(tmp_path: Path) -> None:
    write_decision(tmp_path, "084025", [7, "a", "b"], [{"id": "b"}, {"id": "a"}])
    assert len(arm(tmp_path)) == 1


def test_a_missing_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_decision_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "084025"
    gates.mkdir(parents=True)
    (gates / "proposals_decision.json").write_text("[1, 2]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unparseable_decision_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "084025"
    gates.mkdir(parents=True)
    (gates / "proposals_decision.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_every_shuffled_round_is_reported(tmp_path: Path) -> None:
    write_decision(tmp_path, "084025", ["a", "b"], [{"id": "b"}, {"id": "a"}])
    write_decision(tmp_path, "084026", ["c", "d"], [{"id": "d"}, {"id": "c"}])
    assert len(arm(tmp_path)) == 2


def test_an_ordered_round_beside_a_shuffled_one_stays_silent(tmp_path: Path) -> None:
    write_decision(tmp_path, "084025", ["a", "b"], [{"id": "a"}, {"id": "b"}])
    write_decision(tmp_path, "084026", ["c", "d"], [{"id": "d"}, {"id": "c"}])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "084026" in bad[0]
    assert "084025" not in bad[0]


def test_a_repeated_rejection_in_order_is_silent(tmp_path: Path) -> None:
    write_decision(tmp_path, "084025", ["a", "b", "c"], [{"id": "b"}, {"id": "b"}])
    assert arm(tmp_path) == []


def test_a_filed_list_with_no_usable_names_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "084025", [1, 2], [{"id": "a"}])
    assert arm(tmp_path) == []
