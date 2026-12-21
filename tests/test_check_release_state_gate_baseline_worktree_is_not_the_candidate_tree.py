"""Tests for the gate-baseline-worktree-is-not-the-candidate-tree arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_baseline_worktree_is_not_the_candidate_tree_unbound as arm,
)

REPO = "/data/home/lucasbai/code/mini-vllm"


def _write(root: Path, worktree: object, repo: object = REPO, name: str = "234759") -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "comparison.json").write_text(
        json.dumps({"baseline": {"worktree": worktree}, "candidate": {"repo": repo}}),
        encoding="utf-8",
    )


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_throwaway_checkout_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "/tmp/mini-vllm-baseline-abc/repo")
    assert arm(tmp_path) == []


def test_the_candidate_tree_itself_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, REPO)
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "234759" in bad[0]


def test_a_path_inside_the_candidate_tree_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, REPO + "/benchmarks/tmp")
    assert len(arm(tmp_path)) == 1


def test_a_trailing_slash_does_not_hide_containment(tmp_path: Path) -> None:
    _write(tmp_path, REPO + "/")
    assert len(arm(tmp_path)) == 1


def test_a_dotted_path_does_not_hide_containment(tmp_path: Path) -> None:
    _write(tmp_path, REPO + "/./benchmarks/../tmp")
    assert len(arm(tmp_path)) == 1


def test_a_sibling_directory_with_a_shared_prefix_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, REPO + "-baseline/repo")
    assert arm(tmp_path) == []


def test_a_repo_that_ends_in_a_slash_still_contains(tmp_path: Path) -> None:
    _write(tmp_path, REPO + "/tmp", repo=REPO + "/")
    assert len(arm(tmp_path)) == 1


def test_a_missing_worktree_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "234759"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"baseline": {}, "candidate": {"repo": REPO}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_blank_worktree_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "   ")
    assert arm(tmp_path) == []


def test_a_worktree_that_is_not_text_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, 7)
    assert arm(tmp_path) == []


def test_a_missing_repo_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, REPO, repo=None)
    assert arm(tmp_path) == []


def test_a_repo_that_is_not_text_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, REPO, repo=1)
    assert arm(tmp_path) == []


def test_a_block_that_is_not_a_mapping_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "234759"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"baseline": ["x"], "candidate": {"repo": REPO}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "234759"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_baseline_worktree_is_not_the_candidate_tree_unbound(root)" in text
    assert "bad_gate_baseline_worktree_is_not_the_candidate_tree" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate runs its baseline inside the candidate tree" in text
