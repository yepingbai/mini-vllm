"""Tests for the changed_files path-shape arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _changed_files_are_repo_relative_paths_unbound as arm  # noqa: E402


def _ledger(root: Path, name: str, doc) -> None:
    folder = root / "benchmarks" / "ledger"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps(doc), encoding="utf-8")


def _row(root: Path, *entries) -> None:
    _ledger(root, "061428", {"run_id": "061428", "changed_files": list(entries)})


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_ledger_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_row_without_changed_files_is_silent(tmp_path: Path) -> None:
    _ledger(tmp_path, "061428", {"run_id": "061428"})
    assert arm(tmp_path) == []


def test_a_blank_changed_files_list_is_silent(tmp_path: Path) -> None:
    _row(tmp_path)
    assert arm(tmp_path) == []


def test_a_repo_relative_path_is_silent(tmp_path: Path) -> None:
    _row(tmp_path, "scripts/check_release_state.py", "docs/CYCLE_RUNBOOK.md")
    assert arm(tmp_path) == []


def test_a_path_with_a_dash_and_dots_in_a_name_is_silent(tmp_path: Path) -> None:
    _row(tmp_path, "benchmarks/results/gates/061428/no_gate.json", "tests/test_a..b.py")
    assert arm(tmp_path) == []


def test_an_absolute_path_is_reported(tmp_path: Path) -> None:
    _row(tmp_path, "/data/home/lucasbai/code/mini-vllm/scripts/x.py")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "061428" in bad[0]
    assert "absolute path" in bad[0]


def test_a_path_that_walks_out_of_the_tree_is_reported(tmp_path: Path) -> None:
    _row(tmp_path, "scripts/../scripts/x.py")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "walks out of the tree" in bad[0]


def test_a_current_directory_path_is_reported(tmp_path: Path) -> None:
    _row(tmp_path, "./scripts/x.py")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "current directory" in bad[0]


def test_a_backslash_path_is_reported(tmp_path: Path) -> None:
    _row(tmp_path, "scripts\\x.py")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "backslashes" in bad[0]


def test_a_blank_entry_is_reported(tmp_path: Path) -> None:
    _row(tmp_path, "scripts/x.py", "   ")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "blank entry" in bad[0]


def test_two_bad_entries_are_both_reported(tmp_path: Path) -> None:
    _row(tmp_path, "/abs/x.py", "a/../b.py")
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert "absolute path" in bad[0]
    assert "walks out of the tree" in bad[1]


def test_an_entry_that_is_not_a_string_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, 7, None, "scripts/x.py")
    assert arm(tmp_path) == []


def test_a_list_shaped_ledger_file_is_not_a_row(tmp_path: Path) -> None:
    _ledger(tmp_path, "batch", [{"run_id": "061428", "changed_files": ["/abs/x.py"]}])
    assert arm(tmp_path) == []


def test_an_unreadable_ledger_file_is_ignored(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "ledger"
    folder.mkdir(parents=True)
    (folder / "061428.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_changed_files_are_repo_relative_paths_unbound(root)" in text
    assert "bad_changed_files_are_repo_relative_paths" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a row's changed_files is not a set of repo-relative paths" in text
