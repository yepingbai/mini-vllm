"""Tests for the decision does not both approve and reject a proposal arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _decision_does_not_both_approve_and_reject_a_proposal_unbound as arm  # noqa: E402


def _decision(root: Path, run: str, payload) -> None:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "proposals_decision.json").write_text(json.dumps(payload), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_run_without_a_decision_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results" / "gates" / "093033").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_decision_that_approves_nobody_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "093033", {"rejected": [{"id": "093033-p1"}]})
    assert arm(tmp_path) == []


def test_a_blank_approval_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "093033", {"approved": "  ", "rejected": [{"id": "093033-p1"}]})
    assert arm(tmp_path) == []


def test_a_rejected_side_that_is_not_a_list_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "093033", {"approved": "093033-p1", "rejected": "093033-p1"})
    assert arm(tmp_path) == []


def test_a_rejected_entry_that_is_not_a_record_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "093033", {"approved": "093033-p1", "rejected": ["093033-p1"]})
    assert arm(tmp_path) == []


def test_a_rejected_entry_with_no_id_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "093033", {"approved": "093033-p1", "rejected": [{"why": "x"}]})
    assert arm(tmp_path) == []


def test_an_approval_record_carrying_its_id_is_read(tmp_path: Path) -> None:
    _decision(tmp_path, "093033",
              {"approved": {"id": "093033-p1"}, "rejected": [{"id": "093033-p1"}]})
    assert len(arm(tmp_path)) == 1


def test_disjoint_lists_are_silent(tmp_path: Path) -> None:
    _decision(tmp_path, "093033",
              {"approved": {"id": "093033-p1"},
               "rejected": [{"id": "093033-p2"}, {"id": "093033-p3"}]})
    assert arm(tmp_path) == []


def test_a_bare_string_approval_is_read(tmp_path: Path) -> None:
    _decision(tmp_path, "093033",
              {"approved": "093033-p1", "rejected": [{"id": "093033-p1"}]})
    assert len(arm(tmp_path)) == 1


def test_surrounding_space_does_not_hide_the_contradiction(tmp_path: Path) -> None:
    _decision(tmp_path, "093033",
              {"approved": "093033-p1", "rejected": [{"id": "  093033-p1  "}]})
    assert len(arm(tmp_path)) == 1


def test_the_grandfathered_rounds_are_silent(tmp_path: Path) -> None:
    for run, pid in (("004012", "004012-p8"), ("013036", "013036-r8"),
                     ("023039", "023039-r6")):
        _decision(tmp_path, run, {"approved": pid, "rejected": [{"id": pid}]})
    assert arm(tmp_path) == []


def test_one_contradiction_among_good_rounds_is_one_finding(tmp_path: Path) -> None:
    _decision(tmp_path, "093033", {"approved": "093033-p1", "rejected": [{"id": "093033-p2"}]})
    _decision(tmp_path, "093034", {"approved": "093034-p1", "rejected": [{"id": "093034-p1"}]})
    bad = arm(tmp_path)
    assert len(bad) == 1 and "093034" in bad[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_decision_does_not_both_approve_and_reject_a_proposal_unbound(root)" in text
    assert "bad_decision_does_not_both_approve_and_reject_a_proposal" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a decision both approves and rejects one proposal" in text
