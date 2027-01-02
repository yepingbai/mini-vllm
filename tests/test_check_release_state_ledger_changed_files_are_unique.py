"""Tests for the ledger changed_files uniqueness arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _ledger_changed_files_are_unique_unbound as arm  # noqa: E402


def _row(root: Path, name: str, payload) -> None:
    folder = root / "benchmarks" / "ledger"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps(payload), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_ledger_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_row_without_changed_files_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "130159", {"decision": "rejected"})
    assert arm(tmp_path) == []


def test_an_empty_list_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "130159", {"changed_files": []})
    assert arm(tmp_path) == []


def test_a_distinct_pair_is_silent(tmp_path: Path) -> None:
    _row(tmp_path, "130159", {"changed_files": ["scripts/a.py", "tests/test_a.py"]})
    assert arm(tmp_path) == []


def test_a_single_file_is_silent(tmp_path: Path) -> None:
    _row(tmp_path, "130159", {"changed_files": ["scripts/a.py"]})
    assert arm(tmp_path) == []


def test_a_repeated_file_is_one_finding(tmp_path: Path) -> None:
    _row(tmp_path, "130159", {"changed_files": ["scripts/a.py", "scripts/a.py"]})
    bad = arm(tmp_path)
    assert len(bad) == 1 and "scripts/a.py" in bad[0]


def test_a_triple_repeat_names_the_path_once(tmp_path: Path) -> None:
    _row(tmp_path, "130159", {"changed_files": ["scripts/a.py"] * 3})
    bad = arm(tmp_path)
    assert len(bad) == 1 and bad[0].count("scripts/a.py") == 1


def test_two_repeats_are_named_together(tmp_path: Path) -> None:
    _row(tmp_path, "130159",
         {"changed_files": ["scripts/a.py", "tests/test_a.py", "scripts/a.py", "tests/test_a.py"]})
    bad = arm(tmp_path)
    assert len(bad) == 1 and "scripts/a.py" in bad[0] and "tests/test_a.py" in bad[0]


def test_entries_that_are_not_strings_are_not_counted(tmp_path: Path) -> None:
    _row(tmp_path, "130159", {"changed_files": ["scripts/a.py", 3, None]})
    assert arm(tmp_path) == []


def test_a_blank_entry_does_not_repeat_a_path(tmp_path: Path) -> None:
    _row(tmp_path, "130159", {"changed_files": ["  ", "scripts/a.py", "  "]})
    assert arm(tmp_path) == []


def test_one_contradiction_among_agreeing_rows_is_one_finding(tmp_path: Path) -> None:
    _row(tmp_path, "130159", {"changed_files": ["scripts/a.py"]})
    _row(tmp_path, "130160", {"changed_files": ["scripts/b.py", "scripts/b.py"]})
    _row(tmp_path, "130161", {"changed_files": ["scripts/c.py"]})
    assert len(arm(tmp_path)) == 1


def test_a_row_without_the_field_beside_a_repeat_is_one_finding(tmp_path: Path) -> None:
    _row(tmp_path, "130159", {"decision": "rejected"})
    _row(tmp_path, "130160", {"changed_files": ["scripts/a.py", "scripts/a.py"]})
    assert len(arm(tmp_path)) == 1


def test_a_list_shaped_row_is_ignored(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "ledger"
    folder.mkdir(parents=True)
    (folder / "130159.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_ledger_changed_files_are_unique_unbound(root)" in text
    assert "bad_ledger_changed_files_are_unique" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a ledger row lists the same changed file more than once" in text
