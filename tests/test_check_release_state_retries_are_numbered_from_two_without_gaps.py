"""Tests for the retries-numbered-from-two arm."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _retries_are_numbered_from_two_without_gaps_unbound as arm  # noqa: E402


def _dirs(root: Path, *names: str) -> None:
    for name in names:
        (root / "benchmarks" / "results" / "gates" / name).mkdir(parents=True, exist_ok=True)


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_round_with_no_retry_is_silent(tmp_path: Path) -> None:
    _dirs(tmp_path, "053833")
    assert arm(tmp_path) == []


def test_a_contiguous_pair_is_silent(tmp_path: Path) -> None:
    _dirs(tmp_path, "053833", "053833-r2")
    assert arm(tmp_path) == []


def test_a_contiguous_chain_is_silent(tmp_path: Path) -> None:
    _dirs(tmp_path, "053833", "053833-r2", "053833-r3", "053833-r4")
    assert arm(tmp_path) == []


def test_two_runs_retrying_independently_are_silent(tmp_path: Path) -> None:
    _dirs(tmp_path, "053833", "053833-r2", "054001", "054001-r2", "054001-r3")
    assert arm(tmp_path) == []


def test_a_first_attempt_filed_as_a_retry_is_reported(tmp_path: Path) -> None:
    _dirs(tmp_path, "053833-r1")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "053833-r1" in bad[0]
    assert "attempt 1" in bad[0]


def test_a_gap_in_the_retries_is_reported(tmp_path: Path) -> None:
    _dirs(tmp_path, "053833", "053833-r2", "053833-r4")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "053833-r3" in bad[0]


def test_a_run_retried_only_at_three_is_reported(tmp_path: Path) -> None:
    _dirs(tmp_path, "053833-r3")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "053833-r2" in bad[0]


def test_two_gaps_are_both_reported(tmp_path: Path) -> None:
    _dirs(tmp_path, "053833-r2", "053833-r5")
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert [b.split("/")[1] for b in bad] == ["053833-r3", "053833-r4"]


def test_a_name_that_is_not_a_run_id_is_ignored(tmp_path: Path) -> None:
    _dirs(tmp_path, "aa_calibration", "notes")
    assert arm(tmp_path) == []


def test_a_directory_whose_name_only_looks_retried_is_ignored(tmp_path: Path) -> None:
    _dirs(tmp_path, "05383-r2", "053833-r", "053833-r2-extra")
    assert arm(tmp_path) == []


def test_a_plain_file_in_the_gates_directory_is_ignored(tmp_path: Path) -> None:
    _dirs(tmp_path, "053833-r2")
    (tmp_path / "benchmarks" / "results" / "gates" / "053833-r3").write_text("x", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_retries_are_numbered_from_two_without_gaps_unbound(root)" in text
    assert "bad_retries_are_numbered_from_two_without_gaps" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a run's retries are not numbered from two without gaps" in text
