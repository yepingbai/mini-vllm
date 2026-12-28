"""A round's stated new-test count is the difference its run measured."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_new_tests_count_is_the_difference_the_suite_measured_unbound as arm,
)

RUN = "223415"


def build(
    tmp_path: Path,
    count: object = None,
    passed: object = None,
    baseline: object = None,
    run_id: str = RUN,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    doc: dict[str, object] = {"cycle": run_id}
    if count is not None:
        doc["new_tests_count"] = count
    if passed is not None:
        doc["passed"] = passed
    if baseline is not None:
        doc["baseline"] = baseline
    (base / "pytest.json").write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def test_a_count_matching_the_difference_is_clean(tmp_path: Path) -> None:
    build(tmp_path, 15, 8849, 8834)
    assert arm(tmp_path) == []


def test_a_zero_difference_with_a_zero_count_is_clean(tmp_path: Path) -> None:
    build(tmp_path, 0, 8834, 8834)
    assert arm(tmp_path) == []


def test_a_large_difference_is_clean(tmp_path: Path) -> None:
    build(tmp_path, 53, 563, 510)
    assert arm(tmp_path) == []


def test_a_missing_count_is_clean(tmp_path: Path) -> None:
    build(tmp_path, None, 8849, 8834)
    assert arm(tmp_path) == []


def test_a_missing_passed_total_is_clean(tmp_path: Path) -> None:
    build(tmp_path, 15, None, 8834)
    assert arm(tmp_path) == []


def test_a_missing_baseline_is_clean(tmp_path: Path) -> None:
    build(tmp_path, 15, 8849, None)
    assert arm(tmp_path) == []


def test_a_count_that_is_not_an_integer_is_clean(tmp_path: Path) -> None:
    build(tmp_path, "15", 8849, 8834)
    assert arm(tmp_path) == []


def test_a_passed_total_that_is_not_an_integer_is_clean(tmp_path: Path) -> None:
    build(tmp_path, 15, "8849", 8834)
    assert arm(tmp_path) == []


def test_a_baseline_that_is_not_an_integer_is_clean(tmp_path: Path) -> None:
    build(tmp_path, 15, 8849, "8834")
    assert arm(tmp_path) == []


def test_a_boolean_count_is_clean(tmp_path: Path) -> None:
    build(tmp_path, True, 8849, 8834)
    assert arm(tmp_path) == []


def test_a_boolean_baseline_is_clean(tmp_path: Path) -> None:
    build(tmp_path, 15, 8849, True)
    assert arm(tmp_path) == []


def test_a_count_one_short_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, 14, 8849, 8834)
    bad = arm(tmp_path)
    assert len(bad) == 1 and "a difference of 15" in bad[0]


def test_a_count_one_long_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, 16, 8849, 8834)
    assert len(arm(tmp_path)) == 1


def test_a_count_copied_from_a_neighbour_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, 15, 8864, 8834)
    assert len(arm(tmp_path)) == 1


def test_a_count_above_a_run_that_lost_passes_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, 3, 8830, 8834)
    bad = arm(tmp_path)
    assert len(bad) == 1 and "a difference of -4" in bad[0]


def test_a_missing_gates_dir_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []
