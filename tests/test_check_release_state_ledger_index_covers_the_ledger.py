"""Tests for the cycle-index coverage arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _ledger_index_covers_the_ledger_unbound as arm  # noqa: E402


def _write(root: Path, runs, rows) -> None:
    d = root / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True, exist_ok=True)
    (d / "ledger-index.json").write_text(json.dumps({"runs": runs}), encoding="utf-8")
    led = root / "benchmarks" / "ledger"
    led.mkdir(parents=True, exist_ok=True)
    for name in rows:
        (led / f"{name}.json").write_text("{}", encoding="utf-8")


def test_no_index_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_matching_pair_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, ["a", "b"], ["b", "a"])
    assert arm(tmp_path) == []


def test_a_listed_cycle_without_a_row_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, ["a", "ghost"], ["a"])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "ghost" in rows[0]


def test_a_row_that_is_not_listed_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, ["a"], ["a", "forgotten"])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "forgotten" in rows[0]


def test_both_sides_are_reported_separately(tmp_path: Path) -> None:
    _write(tmp_path, ["ghost"], ["forgotten"])
    assert len(arm(tmp_path)) == 2


def test_a_non_string_entry_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [1, "a"], ["a"])
    assert arm(tmp_path) == []


def test_a_duplicate_name_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, ["a", "a"], ["a"])
    assert arm(tmp_path) == []


def test_an_empty_index_against_an_empty_ledger_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [], [])
    assert arm(tmp_path) == []


def test_an_empty_index_against_a_row_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [], ["a"])
    assert len(arm(tmp_path)) == 1


def test_an_unreadable_index_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True)
    (d / "ledger-index.json").write_text("{", encoding="utf-8")
    led = tmp_path / "benchmarks" / "ledger"
    led.mkdir(parents=True)
    (led / "a.json").write_text("{}", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_index_without_a_runs_list_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [], ["a"])
    (tmp_path / "benchmarks" / "results" / "dashboard" / "ledger-index.json").write_text(
        json.dumps({"count": 1}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_missing_ledger_directory_is_silent(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "dashboard"
    d.mkdir(parents=True)
    (d / "ledger-index.json").write_text(json.dumps({"runs": ["a"]}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_subdirectory_in_the_ledger_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, ["a"], ["a"])
    (tmp_path / "benchmarks" / "ledger" / "nested").mkdir()
    assert arm(tmp_path) == []


def test_a_non_json_file_in_the_ledger_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, ["a"], ["a"])
    (tmp_path / "benchmarks" / "ledger" / "notes.txt").write_text("x", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_ledger_index_covers_the_ledger_unbound(root)" in text
    assert "bad_ledger_index_covers_the_ledger" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "the dashboard's cycle index and the ledger disagree about which cycles exist" in text
