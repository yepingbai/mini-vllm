"""Tests for the verdict-filed-ids-are-the-decisions-filed-ids arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _verdict_filed_ids_are_the_decisions_filed_ids_unbound as arm,
)

IDS = ["205237-p1", "205237-p2", "205237-p3"]


def _round(root: Path, run: str, filed=None, decision_filed=None, verdict="no_gate.json") -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    doc = {"run_id": run}
    if filed is not None:
        doc["proposals"] = {"approved": filed[0] if filed else None, "filed": filed}
    (gate / verdict).write_text(json.dumps(doc), encoding="utf-8")
    if decision_filed is not None:
        (gate / "proposals_decision.json").write_text(
            json.dumps({"run_id": run, "filed": decision_filed}), encoding="utf-8"
        )


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_verdict_filing_what_the_decision_filed_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "205237", IDS, IDS)
    assert arm(tmp_path) == []


def test_the_same_ids_in_another_order_are_still_silent(tmp_path: Path) -> None:
    _round(tmp_path, "205237", IDS, list(reversed(IDS)))
    assert arm(tmp_path) == []


def test_a_gate_verdict_is_read_too(tmp_path: Path) -> None:
    _round(tmp_path, "205237", IDS, IDS, verdict="gate.json")
    assert arm(tmp_path) == []


def test_an_id_the_decision_never_listed_is_one_finding(tmp_path: Path) -> None:
    _round(tmp_path, "205237", IDS, ["205237-p1", "205237-p2"])
    found = arm(tmp_path)
    assert len(found) == 1
    assert "205237-p3" in found[0]
    assert "does not list" in found[0]


def test_an_id_the_decision_filed_and_the_verdict_dropped_is_one_finding(
    tmp_path: Path,
) -> None:
    _round(tmp_path, "205237", ["205237-p1"], IDS)
    found = arm(tmp_path)
    assert len(found) == 1
    assert "205237-p2" in found[0]
    assert "which it does not list" in found[0]


def test_both_injuries_are_two_findings(tmp_path: Path) -> None:
    _round(tmp_path, "205237", ["a-1", "a-2"], ["a-2", "a-3"])
    assert len(arm(tmp_path)) == 2


def test_a_verdict_without_a_proposals_block_is_silence(tmp_path: Path) -> None:
    _round(tmp_path, "205237", None, IDS)
    assert arm(tmp_path) == []


def test_a_verdict_without_a_filed_list_is_silence(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "205237"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text(
        json.dumps({"proposals": {"approved": "205237-p1"}}), encoding="utf-8"
    )
    (gate / "proposals_decision.json").write_text(
        json.dumps({"filed": IDS}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_an_empty_list_on_either_side_is_silence(tmp_path: Path) -> None:
    _round(tmp_path, "205237", [], [])
    assert arm(tmp_path) == []


def test_a_decision_without_a_filed_list_is_silence(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "205237"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text(
        json.dumps({"proposals": {"filed": IDS}}), encoding="utf-8"
    )
    (gate / "proposals_decision.json").write_text('{"run_id": "205237"}', encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_list_of_non_strings_is_silence(tmp_path: Path) -> None:
    _round(tmp_path, "205237", [1, 2], IDS)
    assert arm(tmp_path) == []


def test_no_decision_beside_the_verdict_is_silence(tmp_path: Path) -> None:
    _round(tmp_path, "205237", IDS, None)
    assert arm(tmp_path) == []


def test_a_list_shaped_decision_is_not_a_decision(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "205237"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text(
        json.dumps({"proposals": {"filed": IDS}}), encoding="utf-8"
    )
    (gate / "proposals_decision.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_one_finding_beside_clean_rounds_is_one(tmp_path: Path) -> None:
    _round(tmp_path, "205237", IDS, IDS)
    _round(tmp_path, "205300", ["b-1"], ["b-1", "b-2"])
    _round(tmp_path, "205301", IDS, IDS)
    assert len(arm(tmp_path)) == 1


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_verdict_filed_ids_are_the_decisions_filed_ids_unbound(root)" in text
    assert "bad_verdict_filed_ids_are_the_decisions_filed_ids" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a verdict files ids its decision does not" in text
