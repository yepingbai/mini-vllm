"""Tests for the decision lane_count / filed ids arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _decision_lane_count_counts_its_filed_ids_unbound as arm  # noqa: E402


def _decision(root: Path, run: str, payload) -> None:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "proposals_decision.json").write_text(json.dumps(payload), encoding="utf-8")


def _doc(count, filed, run="121636"):
    return {"run_id": run, "filed": filed, "lane_count": count}


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_decision_without_filed_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "121636", {"run_id": "121636", "lane_count": 2})
    assert arm(tmp_path) == []


def test_a_decision_without_lane_count_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "121636", {"run_id": "121636", "filed": ["121636-p1"]})
    assert arm(tmp_path) == []


def test_a_boolean_lane_count_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "121636", _doc(True, ["121636-p1"]))
    assert arm(tmp_path) == []


def test_a_string_lane_count_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "121636", _doc("1", ["121636-p1"]))
    assert arm(tmp_path) == []


def test_a_filed_that_is_not_a_list_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "121636", {"run_id": "121636", "filed": "121636-p1", "lane_count": 1})
    assert arm(tmp_path) == []


def test_one_lane_filing_one_proposal_is_silent(tmp_path: Path) -> None:
    _decision(tmp_path, "121636", _doc(1, ["121636-p1"]))
    assert arm(tmp_path) == []


def test_three_lanes_filing_three_proposals_are_silent(tmp_path: Path) -> None:
    _decision(tmp_path, "121636", _doc(3, ["121636-p1", "121636-p2", "121636-p3"]))
    assert arm(tmp_path) == []


def test_an_undercount_is_one_finding(tmp_path: Path) -> None:
    _decision(tmp_path, "121636", _doc(1, ["121636-p1", "121636-p2", "121636-p3"]))
    bad = arm(tmp_path)
    assert len(bad) == 1 and "lane_count says 1" in bad[0]


def test_an_overcount_is_one_finding(tmp_path: Path) -> None:
    _decision(tmp_path, "121636", _doc(4, ["121636-p1", "121636-p2"]))
    assert len(arm(tmp_path)) == 1


def test_a_zero_count_over_an_empty_filed_list_is_silent(tmp_path: Path) -> None:
    _decision(tmp_path, "121636", _doc(0, []))
    assert arm(tmp_path) == []


def test_one_contradiction_among_agreeing_decisions_is_one_finding(tmp_path: Path) -> None:
    _decision(tmp_path, "121636", _doc(1, ["121636-p1"]))
    _decision(tmp_path, "121637", _doc(2, ["121637-p1", "121637-p2"]))
    _decision(tmp_path, "121638", _doc(2, ["121638-p1"]))
    assert len(arm(tmp_path)) == 1


def test_a_list_shaped_document_is_refused_by_the_reader(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "121636"
    folder.mkdir(parents=True)
    (folder / "proposals_decision.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_decision_lane_count_counts_its_filed_ids_unbound(root)" in text
    assert "bad_decision_lane_count_counts_its_filed_ids" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a decision's lane count does not count the ids it filed" in text
