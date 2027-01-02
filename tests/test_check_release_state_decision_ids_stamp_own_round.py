"""Tests for the filed-id stamp arm: a decision files ids stamped by its own round."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = getattr(crs, "_a_decision_files_ids_stamped_by_its_own_round" + "_unbound")


def write_decision(root: Path, run_id: str, filed: object, stamp: bool = True) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    doc = {}
    if stamp:
        doc["cycle"] = run_id
    doc["filed"] = filed
    (gates / "proposals_decision.json").write_text(json.dumps(doc), encoding="utf-8")


def test_its_own_stamped_ids_are_silent(tmp_path: Path) -> None:
    write_decision(tmp_path, "171441", ["171441-p1", "171441-p2"])
    assert arm(tmp_path) == []


def test_an_id_stamped_by_the_previous_round_is_reported(tmp_path: Path) -> None:
    write_decision(tmp_path, "171441", ["171441-p1", "165336-p2"])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "165336-p2" in bad[0]


def test_the_message_quotes_the_round_and_the_id(tmp_path: Path) -> None:
    write_decision(tmp_path, "171441", ["165336-p2"])
    message = arm(tmp_path)[0]
    assert "171441" in message
    assert "165336-p2" in message


def test_the_message_names_the_stamp_it_carries(tmp_path: Path) -> None:
    write_decision(tmp_path, "171441", ["165336-p2"])
    assert "165336" in arm(tmp_path)[0]


def test_the_message_says_another_cycle_wrote_it(tmp_path: Path) -> None:
    write_decision(tmp_path, "171441", ["165336-p2"])
    message = arm(tmp_path)[0]
    assert "another cycle" in message or "other" in message


def test_two_foreign_ids_are_two_findings(tmp_path: Path) -> None:
    write_decision(tmp_path, "171441", ["165336-p1", "163028-p2"])
    assert len(arm(tmp_path)) == 2


def test_a_retry_suffix_directory_stamps_the_same_round(tmp_path: Path) -> None:
    write_decision(tmp_path, "024003-r2", ["024003-r2-p1"])
    assert arm(tmp_path) == []


def test_a_plain_retry_id_in_a_retry_directory_is_silent(tmp_path: Path) -> None:
    write_decision(tmp_path, "024003-r2", ["024003-p1"])
    assert arm(tmp_path) == []


def test_an_id_with_no_round_stamp_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "171441", ["p1", "lane-alpha"])
    assert arm(tmp_path) == []


def test_a_five_digit_stamp_is_not_a_round_stamp(tmp_path: Path) -> None:
    write_decision(tmp_path, "171441", ["17144-p1"])
    assert arm(tmp_path) == []


def test_a_decision_without_a_filed_list_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "171441"
    gates.mkdir(parents=True)
    (gates / "proposals_decision.json").write_text(json.dumps({"cycle": "171441"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_filed_list_that_is_not_a_list_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "171441", "171441-p1")
    assert arm(tmp_path) == []


def test_a_decision_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "171441"
    gates.mkdir(parents=True)
    (gates / "proposals_decision.json").write_text(json.dumps(["171441-p1"]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_decision_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "171441"
    gates.mkdir(parents=True)
    (gates / "proposals_decision.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_string_entry_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "171441", [1, None, {"id": "165336-p1"}])
    assert arm(tmp_path) == []


def test_a_missing_gate_tree_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_every_round_is_reported_in_order(tmp_path: Path) -> None:
    write_decision(tmp_path, "171441", ["165336-p1"])
    write_decision(tmp_path, "165336", ["171441-p1"])
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert "171441" in bad[0]
    assert "165336" in bad[1]


def test_a_good_round_beside_a_bad_one_is_silent_for_the_good_one(tmp_path: Path) -> None:
    write_decision(tmp_path, "165336", ["165336-p1"])
    write_decision(tmp_path, "171441", ["163028-p1"])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "171441" in bad[0]
