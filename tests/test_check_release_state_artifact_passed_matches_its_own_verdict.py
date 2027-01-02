"""Tests for the artifact passed/verdict arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _artifact_passed_matches_its_own_verdict_unbound as arm  # noqa: E402


def _artifact(root: Path, run: str, name: str, payload) -> None:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(json.dumps(payload), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_verdict_without_the_flag_is_ignored(tmp_path: Path) -> None:
    _artifact(tmp_path, "112830", "no_gate.json", {"decision": "rejected"})
    assert arm(tmp_path) == []


def test_a_flag_without_a_verdict_is_ignored(tmp_path: Path) -> None:
    _artifact(tmp_path, "112830", "no_gate.json", {"passed": True})
    assert arm(tmp_path) == []


def test_a_string_verdict_flag_is_ignored(tmp_path: Path) -> None:
    _artifact(tmp_path, "112830", "no_gate.json", {"passed": "rejected", "decision": "rejected"})
    assert arm(tmp_path) == []


def test_a_blank_decision_is_ignored(tmp_path: Path) -> None:
    _artifact(tmp_path, "112830", "no_gate.json", {"passed": True, "decision": "   "})
    assert arm(tmp_path) == []


def test_an_accepting_receipt_is_silent(tmp_path: Path) -> None:
    _artifact(tmp_path, "112830", "gate.json", {"passed": True, "decision": "accepted"})
    assert arm(tmp_path) == []


def test_a_rejecting_receipt_is_silent(tmp_path: Path) -> None:
    _artifact(tmp_path, "112830", "no_gate.json", {"passed": False, "decision": "rejected"})
    assert arm(tmp_path) == []


def test_the_older_passed_spelling_still_accepts(tmp_path: Path) -> None:
    _artifact(tmp_path, "082254", "no_gate.json", {"passed": True, "decision": "passed"})
    assert arm(tmp_path) == []


def test_a_head_word_with_prose_is_read(tmp_path: Path) -> None:
    _artifact(tmp_path, "112830", "no_gate.json",
              {"passed": False, "decision": "rejected (gate-inert tooling landing, no gate burned)"})
    assert arm(tmp_path) == []


def test_a_flag_true_beside_a_rejection_is_reported(tmp_path: Path) -> None:
    _artifact(tmp_path, "112830", "no_gate.json", {"passed": True, "decision": "rejected"})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "112830" in bad[0] and "rejected" in bad[0]


def test_a_flag_false_beside_an_acceptance_is_reported(tmp_path: Path) -> None:
    _artifact(tmp_path, "112830", "gate.json", {"passed": False, "decision": "accepted"})
    assert len(arm(tmp_path)) == 1


def test_a_timeout_verdict_is_not_an_acceptance(tmp_path: Path) -> None:
    _artifact(tmp_path, "112830", "no_gate.json", {"passed": True, "decision": "timeout"})
    assert len(arm(tmp_path)) == 1


def test_a_list_shaped_artifact_is_ignored(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "112830"
    folder.mkdir(parents=True)
    (folder / "no_gate.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_artifact_passed_matches_its_own_verdict_unbound(root)" in text
    assert "bad_artifact_passed_matches_its_own_verdict" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "an artifact's passed flag contradicts its own verdict" in text
