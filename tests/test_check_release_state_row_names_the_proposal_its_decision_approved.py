"""Tests for the row-names-its-approved-proposal arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _row_names_the_proposal_its_decision_approved_unbound as arm,
)


def _round(root: Path, run: str, approved_id, proposal_id) -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals_decision.json").write_text(
        json.dumps({"approved": {"id": approved_id}}), encoding="utf-8")
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(
        json.dumps({"proposal_id": proposal_id}), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_row_that_names_the_approved_id_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "182854", "182854-p1", "182854-p1")
    assert arm(tmp_path) == []


def test_a_row_naming_the_global_id_the_round_scoped_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "151003", "151003-profile-attribution", "profile-attribution")
    assert arm(tmp_path) == []


def test_a_row_naming_another_proposal_is_one_finding(tmp_path: Path) -> None:
    _round(tmp_path, "182854", "182854-p1", "182854-p2")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "182854" in bad[0] and "182854-p2" in bad[0] and "182854-p1" in bad[0]


def test_the_finding_says_the_row_accounts_for_a_proposal_never_landed(tmp_path: Path) -> None:
    _round(tmp_path, "182854", "182854-p1", "182854-p2")
    assert "did not land" in arm(tmp_path)[0]


def test_a_row_naming_another_rounds_proposal_is_one_finding(tmp_path: Path) -> None:
    _round(tmp_path, "182854", "182854-p1", "174156-p1")
    bad = arm(tmp_path)
    assert len(bad) == 1 and "174156-p1" in bad[0]


def test_a_decision_with_no_approved_object_is_ignored(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "182854"
    gate.mkdir(parents=True)
    (gate / "proposals_decision.json").write_text(
        json.dumps({"approved": None}), encoding="utf-8")
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    (tmp_path / "benchmarks" / "ledger" / "182854.json").write_text(
        json.dumps({"proposal_id": "whatever"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_decision_with_no_approved_id_is_ignored(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "182854"
    gate.mkdir(parents=True)
    (gate / "proposals_decision.json").write_text(
        json.dumps({"approved": {"title": "no id"}}), encoding="utf-8")
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    (tmp_path / "benchmarks" / "ledger" / "182854.json").write_text(
        json.dumps({"proposal_id": "whatever"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_row_with_no_proposal_id_is_ignored(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "182854"
    gate.mkdir(parents=True)
    (gate / "proposals_decision.json").write_text(
        json.dumps({"approved": {"id": "182854-p1"}}), encoding="utf-8")
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    (tmp_path / "benchmarks" / "ledger" / "182854.json").write_text(
        json.dumps({"decision": "timeout"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_blank_proposal_id_is_ignored(tmp_path: Path) -> None:
    _round(tmp_path, "182854", "182854-p1", "   ")
    assert arm(tmp_path) == []


def test_a_round_with_no_ledger_row_is_ignored(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "182854"
    gate.mkdir(parents=True)
    (gate / "proposals_decision.json").write_text(
        json.dumps({"approved": {"id": "182854-p1"}}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_list_shaped_record_is_refused_by_the_reader(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "182854"
    gate.mkdir(parents=True)
    (gate / "proposals_decision.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_one_finding_beside_clean_rounds_is_one(tmp_path: Path) -> None:
    _round(tmp_path, "182854", "182854-p1", "182854-p1")
    _round(tmp_path, "182900", "182900-p1", "182900-p7")
    _round(tmp_path, "182901", "182901-profile", "profile")
    assert len(arm(tmp_path)) == 1


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_row_names_the_proposal_its_decision_approved_unbound(root)" in text
    assert "bad_row_names_the_proposal_its_decision_approved" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a row names a proposal its decision did not approve" in text
