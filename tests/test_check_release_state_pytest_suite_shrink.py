"""Tests for the pytest suite-shrink arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _pytest_suite_shrink_unbound as arm  # noqa: E402


def _record(root: Path, run: str, passed=None, baseline=None) -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    document: dict = {"run_id": run}
    if passed is not None:
        document["passed"] = passed
    if baseline is not None:
        document["baseline"] = baseline
    (gate / "pytest.json").write_text(json.dumps(document), encoding="utf-8")


def _pair(root: Path, run: str, now, was) -> None:
    _record(root, run, passed=now, baseline={"passed": was, "failed": 0})


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_record_without_a_baseline_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "192142", passed=1980)
    assert arm(tmp_path) == []


def test_a_baseline_without_a_passed_count_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "192142", passed=1980, baseline={"failed": 0})
    assert arm(tmp_path) == []


def test_a_record_without_a_published_count_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "192142", baseline={"passed": 1964})
    assert arm(tmp_path) == []


def test_a_baseline_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "192142", passed=1980, baseline=[1964])
    assert arm(tmp_path) == []


def test_a_growing_suite_is_silent(tmp_path: Path) -> None:
    _pair(tmp_path, "192142", 1980, 1964)
    assert arm(tmp_path) == []


def test_an_unchanged_suite_is_silent(tmp_path: Path) -> None:
    _pair(tmp_path, "192142", 1964, 1964)
    assert arm(tmp_path) == []


def test_a_suite_that_shrank_by_one_is_reported(tmp_path: Path) -> None:
    _pair(tmp_path, "192142", 1963, 1964)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "192142" in rows[0]
    assert "1963" in rows[0]
    assert "1964" in rows[0]


def test_a_suite_that_shrank_by_many_names_the_loss(tmp_path: Path) -> None:
    _pair(tmp_path, "192142", 1950, 1980)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "30" in rows[0]


def test_a_zero_published_count_is_reported(tmp_path: Path) -> None:
    _pair(tmp_path, "192142", 0, 1964)
    assert len(arm(tmp_path)) == 1


def test_a_float_published_count_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "192142", passed=1963.5, baseline={"passed": 1964})
    assert arm(tmp_path) == []


def test_a_boolean_published_count_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "192142", passed=True, baseline={"passed": 1964})
    assert arm(tmp_path) == []


def test_a_string_published_count_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "192142", passed="1963", baseline={"passed": 1964})
    assert arm(tmp_path) == []


def test_each_run_is_reported_separately(tmp_path: Path) -> None:
    _pair(tmp_path, "192142", 1963, 1964)
    _pair(tmp_path, "192143", 1950, 1964)
    rows = arm(tmp_path)
    assert len(rows) == 2
    assert any("192142" in row for row in rows)
    assert any("192143" in row for row in rows)


def test_a_growing_run_does_not_hide_a_shrinking_one(tmp_path: Path) -> None:
    _pair(tmp_path, "192142", 1980, 1964)
    _pair(tmp_path, "192143", 1963, 1964)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "192143" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_pytest_suite_shrink_unbound(root)" in text
    assert "bad_pytest_suite_shrink" in text
    assert arm(root) == []
