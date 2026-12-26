"""Tests for the landed-files-are-what-was-filed arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _landed_files_are_the_files_its_proposal_filed_unbound as arm,
)


def _round(root: Path, run: str, filed, landed, approved_id: str | None = None) -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    pid = approved_id or f"{run}-p1"
    (gate / "proposals.json").write_text(
        json.dumps({"proposals": [{"id": pid, "files": filed}]}), encoding="utf-8")
    (gate / "proposals_decision.json").write_text(
        json.dumps({"approved": {"id": pid, "landed": {"files": landed}}}),
        encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_approval_that_lands_what_it_filed_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "184440", ["scripts/a.py"], ["scripts/a.py"])
    assert arm(tmp_path) == []


def test_the_order_of_the_two_lists_is_not_judged(tmp_path: Path) -> None:
    _round(tmp_path, "184440", ["scripts/a.py", "tests/b.py"],
           ["tests/b.py", "scripts/a.py"])
    assert arm(tmp_path) == []


def test_a_filed_file_that_never_landed_is_one_finding(tmp_path: Path) -> None:
    _round(tmp_path, "184440", ["scripts/a.py", "tests/b.py"], ["scripts/a.py"])
    bad = arm(tmp_path)
    assert len(bad) == 1 and "tests/b.py" in bad[0] and "never landed" in bad[0]


def test_a_landed_file_that_was_never_filed_is_one_finding(tmp_path: Path) -> None:
    _round(tmp_path, "184440", ["scripts/a.py"], ["scripts/a.py", "src/sneaky.py"])
    bad = arm(tmp_path)
    assert len(bad) == 1 and "src/sneaky.py" in bad[0] and "never filed" in bad[0]


def test_a_swap_is_two_findings_that_name_the_round(tmp_path: Path) -> None:
    _round(tmp_path, "184440", ["scripts/a.py"], ["scripts/b.py"])
    bad = arm(tmp_path)
    assert len(bad) == 2 and all("184440" in one for one in bad)


def test_a_round_with_no_filing_is_ignored(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "184440"
    gate.mkdir(parents=True)
    (gate / "proposals_decision.json").write_text(
        json.dumps({"approved": {"id": "184440-p1", "landed": {"files": ["scripts/a.py"]}}}),
        encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_approval_with_no_landed_list_is_ignored(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "184440"
    gate.mkdir(parents=True)
    (gate / "proposals.json").write_text(
        json.dumps({"proposals": [{"id": "184440-p1", "files": ["scripts/a.py"]}]}),
        encoding="utf-8")
    (gate / "proposals_decision.json").write_text(
        json.dumps({"approved": {"id": "184440-p1"}}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_empty_landed_list_is_ignored(tmp_path: Path) -> None:
    _round(tmp_path, "184440", ["scripts/a.py"], [])
    assert arm(tmp_path) == []


def test_a_filing_that_names_another_id_is_ignored(tmp_path: Path) -> None:
    _round(tmp_path, "184440", ["scripts/a.py"], ["scripts/b.py"], approved_id="184440-p9")
    gate = tmp_path / "benchmarks" / "results" / "gates" / "184440"
    (gate / "proposals.json").write_text(
        json.dumps({"proposals": [{"id": "184440-p1", "files": ["scripts/a.py"]}]}),
        encoding="utf-8")
    (gate / "proposals_decision.json").write_text(
        json.dumps({"approved": {"id": "184440-p9", "landed": {"files": ["scripts/b.py"]}}}),
        encoding="utf-8")
    assert arm(tmp_path) == []


def test_entries_that_are_not_strings_name_no_path(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "184440"
    gate.mkdir(parents=True)
    (gate / "proposals.json").write_text(
        json.dumps({"proposals": [{"id": "184440-p1", "files": ["scripts/a.py", 7]}]}),
        encoding="utf-8")
    (gate / "proposals_decision.json").write_text(
        json.dumps({"approved": {"id": "184440-p1", "landed": {"files": ["scripts/a.py", "   "]}}}),
        encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_filing_without_a_proposals_list_is_ignored(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "184440"
    gate.mkdir(parents=True)
    (gate / "proposals.json").write_text(json.dumps({"run_id": "184440"}), encoding="utf-8")
    (gate / "proposals_decision.json").write_text(
        json.dumps({"approved": {"id": "184440-p1", "landed": {"files": ["scripts/a.py"]}}}),
        encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_list_shaped_record_is_refused_by_the_reader(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "184440"
    gate.mkdir(parents=True)
    (gate / "proposals.json").write_text("[]", encoding="utf-8")
    (gate / "proposals_decision.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_one_finding_beside_clean_rounds_is_one(tmp_path: Path) -> None:
    _round(tmp_path, "184440", ["scripts/a.py"], ["scripts/a.py"])
    _round(tmp_path, "184500", ["scripts/a.py"], ["scripts/b.py"])
    _round(tmp_path, "184600", ["scripts/c.py"], ["scripts/c.py"])
    assert len(arm(tmp_path)) == 2


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_landed_files_are_the_files_its_proposal_filed_unbound(root)" in text
    assert "bad_landed_files_are_the_files_its_proposal_filed" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "an approval lands files its proposal never filed" in text
