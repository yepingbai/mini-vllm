"""Tests for the ledger base_sha arm."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _base_sha_is_a_commit_the_archive_holds_unbound as arm  # noqa: E402


def _archive(tmp_path: Path) -> Path:
    """A throwaway git repository with one commit, so shas can really resolve."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(
        ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t",
         "commit", "-q", "--allow-empty", "-m", "base"],
        check=True,
    )
    return tmp_path


def _head(root: Path) -> str:
    return subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()


def _ledger(root: Path, name: str, doc) -> None:
    folder = root / "benchmarks" / "ledger"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps(doc), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_ledger_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_row_outside_a_repository_is_silent(tmp_path: Path) -> None:
    _ledger(tmp_path, "055600", {"run_id": "055600", "base_sha": "deadbeef"})
    assert arm(tmp_path) == []


def test_a_row_without_a_base_sha_is_silent(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    _ledger(root, "055600", {"run_id": "055600"})
    assert arm(root) == []


def test_a_blank_base_sha_is_silent(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    _ledger(root, "055600", {"run_id": "055600", "base_sha": "   "})
    assert arm(root) == []


def test_a_word_marker_base_sha_is_silent(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    _ledger(root, "055600", {"run_id": "055600", "base_sha": "PENDING"})
    assert arm(root) == []


def test_a_value_that_is_not_hexadecimal_is_silent(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    _ledger(root, "055600", {"run_id": "055600", "base_sha": "zzzzzzz"})
    assert arm(root) == []


def test_a_base_sha_the_repository_holds_is_silent(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    _ledger(root, "055600", {"run_id": "055600", "base_sha": _head(root)})
    assert arm(root) == []


def test_a_short_base_sha_the_repository_holds_is_silent(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    _ledger(root, "055600", {"run_id": "055600", "base_sha": _head(root)[:7]})
    assert arm(root) == []


def test_a_base_sha_the_repository_does_not_hold_is_reported(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    _ledger(root, "055600", {"run_id": "055600", "base_sha": "0123456789"})
    bad = arm(root)
    assert len(bad) == 1
    assert "055600" in bad[0]
    assert "0123456789" in bad[0]
    assert "no reference point" in bad[0]


def test_a_second_row_naming_the_same_missing_base_is_reported_too(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    _ledger(root, "055600", {"run_id": "055600", "base_sha": "0123456789"})
    _ledger(root, "060100", {"run_id": "060100", "base_sha": "0123456789"})
    bad = arm(root)
    assert len(bad) == 2
    assert "055600" in bad[0]
    assert "060100" in bad[1]


def test_a_list_shaped_ledger_file_is_not_a_row(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    _ledger(root, "batch", [{"run_id": "055600", "base_sha": "0123456789"}])
    assert arm(root) == []


def test_a_row_that_is_not_an_object_is_ignored(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    _ledger(root, "batch", ["055600", 7, None])
    assert arm(root) == []


def test_an_unreadable_ledger_file_is_ignored(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    folder = root / "benchmarks" / "ledger"
    folder.mkdir(parents=True)
    (folder / "055600.json").write_text("{not json", encoding="utf-8")
    assert arm(root) == []


def test_a_file_that_is_not_a_ledger_row_is_ignored(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    folder = root / "benchmarks" / "ledger"
    folder.mkdir(parents=True)
    (folder / "notes.txt").write_text("base_sha 0123456789", encoding="utf-8")
    assert arm(root) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_base_sha_is_a_commit_the_archive_holds_unbound(root)" in text
    assert "bad_base_sha_is_a_commit_the_archive_holds" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a round's base_sha is not a commit the archive holds" in text
