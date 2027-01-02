"""Tests for the gate-candidate-repo-is-the-archive-it-is-filed-in arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_candidate_repo_is_the_archive_it_is_filed_in_unbound as arm,
)


def _write(root: Path, repo: object, name: str = "000230") -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "comparison.json").write_text(
        json.dumps({"candidate": {"repo": repo}}), encoding="utf-8"
    )


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_archive_itself_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, str(tmp_path))
    assert arm(tmp_path) == []


def test_a_dotted_spelling_of_the_archive_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, str(tmp_path) + "/./")
    assert arm(tmp_path) == []


def test_another_checkout_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, str(tmp_path.parent / "somewhere-else"))
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "000230" in bad[0]


def test_a_subdirectory_of_the_archive_is_reported(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir()
    _write(tmp_path, str(tmp_path / "benchmarks"))
    assert len(arm(tmp_path)) == 1


def test_a_missing_repo_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "000230"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({"candidate": {}}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_blank_repo_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "   ")
    assert arm(tmp_path) == []


def test_a_repo_that_is_not_text_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, 42)
    assert arm(tmp_path) == []


def test_a_candidate_that_is_not_a_mapping_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "000230"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({"candidate": [str(tmp_path)]}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_no_candidate_block_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "000230"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({"run_id": "000230"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "000230"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "000230"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps([1]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_candidate_repo_is_the_archive_it_is_filed_in_unbound(root)" in text
    assert "bad_gate_candidate_repo_is_the_archive_it_is_filed_in" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate names a candidate repo that is not this archive" in text
