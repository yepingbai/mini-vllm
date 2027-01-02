"""Tests for the pytest passed is not below its own baseline arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _pytest_passed_is_not_below_its_own_baseline_unbound as arm  # noqa: E402


def _round(root: Path, name: str, payload) -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pytest.json").write_text(json.dumps(payload), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_round_without_a_pytest_record_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results" / "gates" / "091238").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_record_without_a_baseline_is_ignored(tmp_path: Path) -> None:
    _round(tmp_path, "091238", {"passed": 10})
    assert arm(tmp_path) == []


def test_a_record_without_a_passed_count_is_ignored(tmp_path: Path) -> None:
    _round(tmp_path, "091238", {"baseline": {"passed": 10}})
    assert arm(tmp_path) == []


def test_a_baseline_that_is_not_a_mapping_is_ignored(tmp_path: Path) -> None:
    _round(tmp_path, "091238", {"passed": 10, "baseline": 9})
    assert arm(tmp_path) == []


def test_a_non_integer_passed_count_is_ignored(tmp_path: Path) -> None:
    _round(tmp_path, "091238", {"passed": "10", "baseline": {"passed": 9}})
    assert arm(tmp_path) == []


def test_a_boolean_passed_count_is_ignored(tmp_path: Path) -> None:
    _round(tmp_path, "091238", {"passed": True, "baseline": {"passed": 1}})
    assert arm(tmp_path) == []


def test_a_non_integer_baseline_is_ignored(tmp_path: Path) -> None:
    _round(tmp_path, "091238", {"passed": 10, "baseline": {"passed": None}})
    assert arm(tmp_path) == []


def test_growth_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "091238", {"passed": 4210, "baseline": {"passed": 4194}})
    assert arm(tmp_path) == []


def test_an_equal_count_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "091238", {"passed": 4194, "baseline": {"passed": 4194}})
    assert arm(tmp_path) == []


def test_a_shrunken_suite_is_reported(tmp_path: Path) -> None:
    _round(tmp_path, "091238", {"passed": 4180, "baseline": {"passed": 4194}})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "091238" in bad[0] and "4180" in bad[0] and "4194" in bad[0]


def test_one_shrinking_round_among_good_rounds_is_one_finding(tmp_path: Path) -> None:
    _round(tmp_path, "091238", {"passed": 4210, "baseline": {"passed": 4194}})
    _round(tmp_path, "091239", {"passed": 4200, "baseline": {"passed": 4210}})
    _round(tmp_path, "091240", {"passed": 4190, "baseline": {"passed": 4190}})
    assert len(arm(tmp_path)) == 1


def test_the_report_names_the_record_it_read(tmp_path: Path) -> None:
    _round(tmp_path, "091238", {"passed": 1, "baseline": {"passed": 2}})
    assert "gates/091238/pytest.json" in arm(tmp_path)[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_pytest_passed_is_not_below_its_own_baseline_unbound(root)" in text
    assert "bad_pytest_passed_is_not_below_its_own_baseline" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a pytest record passes fewer tests than its own baseline" in text
