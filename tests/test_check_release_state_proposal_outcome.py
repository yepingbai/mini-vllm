"""Tests for the proposal outcome-word arm of check_release_state."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _proposal_outcome_word_unbound as arm  # noqa: E402


def _gate(tmp_path: Path, run: str, proposals, decision) -> Path:
    directory = tmp_path / "benchmarks" / "results" / "gates" / run
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "proposals.json").write_text(
        json.dumps({"run_id": run, "proposals": proposals}, ensure_ascii=False),
        encoding="utf-8",
    )
    if decision is not None:
        (directory / "proposals_decision.json").write_text(
            json.dumps(decision, ensure_ascii=False), encoding="utf-8"
        )
    return tmp_path


def _dec(approved_id, rejected_ids) -> dict:
    return {"run_id": "110539", "approved": {"id": approved_id},
            "rejected": [{"id": r} for r in rejected_ids]}


def test_missing_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_directory_without_decision_is_silent(tmp_path: Path) -> None:
    root = _gate(tmp_path, "110539", [{"id": "a", "outcome": "approved"}], None)
    assert arm(root) == []


def test_agreeing_words_are_silent(tmp_path: Path) -> None:
    root = _gate(
        tmp_path, "110539",
        [{"id": "a", "outcome": "approved"}, {"id": "b", "outcome": "rejected"}],
        _dec("a", ["b"]),
    )
    assert arm(root) == []


def test_proposal_saying_approved_but_not_the_approved_one_is_reported(
    tmp_path: Path,
) -> None:
    root = _gate(tmp_path, "110539", [{"id": "b", "outcome": "approved"}], _dec("a", []))
    assert arm(root) == [
        "gates/110539/proposals.json calls b approved, but proposals_decision.json approves 'a'"
    ]


def test_one_approved_id_over_two_claimants_reports_the_other(tmp_path: Path) -> None:
    root = _gate(
        tmp_path, "110539",
        [{"id": "a", "outcome": "approved"}, {"id": "c", "outcome": "approved"}],
        _dec("a", []),
    )
    assert len(arm(root)) == 1


def test_proposal_saying_rejected_but_not_listed_is_reported(tmp_path: Path) -> None:
    root = _gate(tmp_path, "110539", [{"id": "b", "outcome": "rejected"}], _dec("a", []))
    assert arm(root) == [
        "gates/110539/proposals.json calls b rejected, but proposals_decision.json does not list it as rejected"
    ]


def test_proposal_without_an_outcome_word_is_not_judged(tmp_path: Path) -> None:
    root = _gate(tmp_path, "110539", [{"id": "b"}], _dec("a", []))
    assert arm(root) == []


def test_proposal_with_a_null_outcome_is_not_judged(tmp_path: Path) -> None:
    root = _gate(tmp_path, "110539", [{"id": "b", "outcome": None}], _dec("a", []))
    assert arm(root) == []


def test_unknown_outcome_word_is_not_judged(tmp_path: Path) -> None:
    root = _gate(tmp_path, "110539", [{"id": "b", "outcome": "deferred"}], _dec("a", []))
    assert arm(root) == []


def test_a_list_shaped_proposals_file_is_not_judged(tmp_path: Path) -> None:
    """``load`` normalises a top-level list to ``{}``; a shape no real gate uses
    is not read as a finding."""
    directory = tmp_path / "benchmarks" / "results" / "gates" / "110539"
    directory.mkdir(parents=True)
    (directory / "proposals.json").write_text(
        json.dumps([{"id": "b", "outcome": "approved"}], ensure_ascii=False),
        encoding="utf-8",
    )
    (directory / "proposals_decision.json").write_text(
        json.dumps({"run_id": "110539", "approved": {"id": "a"}, "rejected": []}),
        encoding="utf-8",
    )
    assert arm(tmp_path) == []


def test_a_decision_without_a_rejected_list_reports_a_rejected_claim(
    tmp_path: Path,
) -> None:
    directory = tmp_path / "benchmarks" / "results" / "gates" / "110539"
    directory.mkdir(parents=True)
    (directory / "proposals.json").write_text(
        json.dumps({"run_id": "110539", "proposals": [{"id": "b", "outcome": "rejected"}]}),
        encoding="utf-8",
    )
    (directory / "proposals_decision.json").write_text(
        json.dumps({"run_id": "110539", "approved": {"id": "a"}}), encoding="utf-8"
    )
    assert arm(tmp_path) == [
        "gates/110539/proposals.json calls b rejected, but proposals_decision.json does not list it as rejected"
    ]


def test_a_decision_with_an_empty_approved_map_reports_an_approved_claim(
    tmp_path: Path,
) -> None:
    root = _gate(
        tmp_path, "110539", [{"id": "b", "outcome": "approved"}],
        {"run_id": "110539", "approved": {}, "rejected": []},
    )
    assert arm(root) == [
        "gates/110539/proposals.json calls b approved, but proposals_decision.json approves None"
    ]


def test_two_directories_each_report_their_own_problem(tmp_path: Path) -> None:
    root = _gate(tmp_path, "110539", [{"id": "b", "outcome": "approved"}], _dec("a", []))
    _gate(root, "110540", [{"id": "c", "outcome": "rejected"}], _dec("a", []))
    assert len(arm(root)) == 2


def test_unreadable_proposals_are_not_judged(tmp_path: Path) -> None:
    root = _gate(tmp_path, "110539", [{"id": "b", "outcome": "approved"}], _dec("a", []))
    (root / "benchmarks" / "results" / "gates" / "110539" / "proposals.json").write_text("{oops")
    assert arm(root) == []


def test_the_real_archive_agrees_with_every_outcome_word() -> None:
    root = Path(__file__).resolve().parents[1]
    assert arm(root) == []
