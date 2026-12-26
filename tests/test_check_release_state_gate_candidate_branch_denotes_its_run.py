"""Tests for the gate-candidate-branch-denotes-its-run arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_candidate_branch_denotes_its_run_unbound as arm,
)

OWN = "bench-dev-improved-001654-agent1"


def _write(root: Path, branch: object, name: str = "001654") -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "comparison.json").write_text(
        json.dumps({"candidate": {"branch": branch}}), encoding="utf-8"
    )


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_rounds_own_branch_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, OWN)
    assert arm(tmp_path) == []


def test_a_retry_suffix_still_denotes_the_run(tmp_path: Path) -> None:
    _write(tmp_path, "bench-dev-improved-001654-agent1-r2")
    assert arm(tmp_path) == []


def test_another_rounds_branch_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "bench-dev-improved-112233-agent1")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "001654" in bad[0]


def test_the_destination_branch_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "prerelease")
    assert len(arm(tmp_path)) == 1


def test_the_grandfathered_round_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "prerelease", name="113627")
    assert arm(tmp_path) == []


def test_a_missing_branch_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "001654"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({"candidate": {}}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_null_branch_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, None)
    assert arm(tmp_path) == []


def test_a_blank_branch_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "   ")
    assert arm(tmp_path) == []


def test_a_branch_that_is_not_text_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, 1654)
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "not a branch name" in bad[0]


def test_a_candidate_that_is_not_a_mapping_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "001654"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({"candidate": [OWN]}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "001654"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "001654"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps([1]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_candidate_branch_denotes_its_run_unbound(root)" in text
    assert "bad_gate_candidate_branch_denotes_its_run" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate measured a branch that does not denote its own round" in text
