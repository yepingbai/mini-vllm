"""Tests for the gate commit identity arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _gate_commit_identity_unbound as arm  # noqa: E402


def _gate(root: Path, run: str, candidate=None, accuracy=None) -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    document = {"run_id": run}
    if candidate is not None:
        document["candidate"] = candidate
    if accuracy is not None:
        document["accuracy"] = accuracy
    (gate / "comparison.json").write_text(json.dumps(document), encoding="utf-8")
    return root


def _candidate(sha: str = "a" * 40, branch: str = "bench-dev-improved-163009-agent1") -> dict:
    return {"sha": sha, "branch": branch}


def _accuracy(sha: str = "a" * 40, branch: str = "bench-dev-improved-163009-agent1") -> dict:
    return {"git_commit": sha, "git_branch": branch}


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_same_commit_in_both_halves_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "163009", _candidate(), _accuracy())
    assert arm(tmp_path) == []


def test_a_different_certified_commit_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "163009", _candidate(), _accuracy(sha="b" * 40))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/163009/comparison.json" in rows[0]
    assert "a" * 40 in rows[0]
    assert "b" * 40 in rows[0]


def test_a_different_certified_branch_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "163009", _candidate(), _accuracy(branch="bench-dev-improved-999999-agent1"))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "bench-dev-improved-999999-agent1" in rows[0]


def test_both_halves_can_differ_at_once(tmp_path: Path) -> None:
    _gate(tmp_path, "163009", _candidate(), _accuracy("b" * 40, "other-branch"))
    assert len(arm(tmp_path)) == 2


def test_a_missing_candidate_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "163009", None, _accuracy())
    assert arm(tmp_path) == []


def test_a_missing_accuracy_block_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "163009", _candidate(), None)
    assert arm(tmp_path) == []


def test_a_non_mapping_candidate_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "163009", [], _accuracy())
    assert arm(tmp_path) == []


def test_an_absent_timed_sha_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "163009", {"branch": "x"}, _accuracy(branch="x"))
    assert arm(tmp_path) == []


def test_an_absent_certified_sha_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "163009", _candidate(branch="x"), {"git_branch": "x"})
    assert arm(tmp_path) == []


def test_an_absent_branch_pair_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "163009", {"sha": "a" * 40}, {"git_commit": "a" * 40})
    assert arm(tmp_path) == []


def test_non_string_identity_fields_are_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "163009", {"sha": 7, "branch": None}, {"git_commit": "a" * 40})
    assert arm(tmp_path) == []


def test_a_non_mapping_document_is_silent(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "163009"
    gate.mkdir(parents=True)
    (gate / "comparison.json").write_text(json.dumps([1]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_gate_is_silent(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "163009"
    gate.mkdir(parents=True)
    (gate / "comparison.json").write_text("{bad", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_offending_gate_gets_its_own_row(tmp_path: Path) -> None:
    _gate(tmp_path, "111111", _candidate(), _accuracy())
    _gate(tmp_path, "222222", _candidate(), _accuracy(sha="c" * 40))
    _gate(tmp_path, "333333", _candidate(), _accuracy(branch="z"))
    rows = arm(tmp_path)
    assert len(rows) == 2
    assert rows[0].startswith("gates/222222/comparison.json")
    assert rows[1].startswith("gates/333333/comparison.json")
