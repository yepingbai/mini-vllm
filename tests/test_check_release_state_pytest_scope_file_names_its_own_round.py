"""Tests for the pytest scope file names its own round arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _pytest_scope_file_names_its_own_round_unbound as arm  # noqa: E402


def _round(root: Path, name: str, scope) -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pytest.json").write_text(json.dumps({"scope_file": scope}), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_round_without_a_pytest_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "080902"
    folder.mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_scope_file_that_is_not_a_string_is_ignored(tmp_path: Path) -> None:
    _round(tmp_path, "080902", 265)
    assert arm(tmp_path) == []


def test_a_blank_scope_file_is_ignored(tmp_path: Path) -> None:
    _round(tmp_path, "080902", "   ")
    assert arm(tmp_path) == []


def test_an_absolute_path_carrying_the_round_id_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "080902", "/tmp/scope080902.txt")
    assert arm(tmp_path) == []


def test_a_bare_basename_carrying_the_round_id_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "080902", "scope080902.txt")
    assert arm(tmp_path) == []


def test_a_path_with_the_round_id_in_a_directory_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "080902", "/tmp/080902/scope-final.txt")
    assert arm(tmp_path) == []


def test_a_retry_may_run_its_base_id_slice(tmp_path: Path) -> None:
    _round(tmp_path, "080902-r2", "/tmp/scope080902.txt")
    assert arm(tmp_path) == []


def test_a_foreign_scope_file_is_reported(tmp_path: Path) -> None:
    _round(tmp_path, "080902", "/tmp/scope075615.txt")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "080902" in bad[0] and "075615" in bad[0]


def test_the_report_quotes_the_path_it_read(tmp_path: Path) -> None:
    _round(tmp_path, "080902", "/tmp/scope075615.txt")
    assert "'/tmp/scope075615.txt'" in arm(tmp_path)[0]


def test_the_grandfathered_round_105130_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "105130", "/tmp/scope103158.txt")
    assert arm(tmp_path) == []


def test_the_grandfathered_round_112445_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "112445", "/tmp/scope110539.txt")
    assert arm(tmp_path) == []


def test_one_foreign_scope_among_good_rounds_is_one_finding(tmp_path: Path) -> None:
    _round(tmp_path, "080902", "/tmp/scope080902.txt")
    _round(tmp_path, "080903", "/tmp/scope080903.txt")
    _round(tmp_path, "080904", "/tmp/scope080901.txt")
    assert len(arm(tmp_path)) == 1


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_pytest_scope_file_names_its_own_round_unbound(root)" in text
    assert "bad_pytest_scope_file_names_its_own_round" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a pytest scope file does not belong to the round that ran it" in text
