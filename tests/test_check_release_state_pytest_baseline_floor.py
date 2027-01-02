"""A pytest run passes at least the baseline it names."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_pytest_run_passed_at_least_the_baseline_it_names_unbound as arm,
)


def record(baseline: object = 8000, passed: object = 8069, run_id: object = "124926") -> dict[str, object]:
    row: dict[str, object] = {"passed": passed, "failed": 0}
    if baseline is not None:
        row["baseline"] = {"passed": baseline, "files": 523}
    if run_id is not None:
        row["run_id"] = run_id
    return row


def build(tmp_path: Path, rows: dict[str, object] | None = None, text: str | None = None) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates"
    base.mkdir(parents=True, exist_ok=True)
    if rows is None:
        rows = {"124926": record()}
    for name, body in rows.items():
        target = base / name
        target.mkdir(parents=True, exist_ok=True)
        (target / "pytest.json").write_text(
            body if isinstance(body, str) else json.dumps(body), encoding="utf-8"
        )
    if text is not None:
        target = base / text
        target.mkdir(parents=True, exist_ok=True)
        (target / "pytest.json").write_text("{not json", encoding="utf-8")
    return tmp_path


def test_a_grown_slice_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_an_equal_slice_is_clean(tmp_path: Path) -> None:
    build(tmp_path, rows={"124926": record(baseline=8069, passed=8069)})
    assert arm(tmp_path) == []


def test_a_shrunken_slice_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, rows={"124926": record(baseline=8000, passed=7999)})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "passed 7999" in report[0]
    assert "baseline that passed 8000" in report[0]


def test_a_negative_baseline_is_still_compared(tmp_path: Path) -> None:
    build(tmp_path, rows={"124926": record(baseline=-1, passed=0)})
    assert arm(tmp_path) == []


def test_a_record_without_a_baseline_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rows={"124926": record(baseline=None)})
    assert arm(tmp_path) == []


def test_a_baseline_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rows={"124926": {"passed": 10, "baseline": 8000}})
    assert arm(tmp_path) == []


def test_a_baseline_without_a_passed_count_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rows={"124926": {"passed": 10, "baseline": {"files": 3}}})
    assert arm(tmp_path) == []


def test_a_boolean_baseline_count_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rows={"124926": record(baseline=True, passed=0)})
    assert arm(tmp_path) == []


def test_a_float_baseline_count_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rows={"124926": record(baseline=8000.0, passed=10)})
    assert arm(tmp_path) == []


def test_a_record_without_a_run_count_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rows={"124926": {"baseline": {"passed": 8000}}})
    assert arm(tmp_path) == []


def test_a_boolean_run_count_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rows={"124926": record(passed=False)})
    assert arm(tmp_path) == []


def test_two_shrunken_records_are_both_reported(tmp_path: Path) -> None:
    build(
        tmp_path,
        rows={
            "124926": record(baseline=8000, passed=7999, run_id="124926"),
            "124927": record(baseline=8000, passed=10, run_id="124927"),
        },
    )
    report = arm(tmp_path)
    assert len(report) == 2
    assert any(line.startswith("124926:") for line in report)
    assert any(line.startswith("124927:") for line in report)


def test_the_directory_names_a_record_without_a_run_id(tmp_path: Path) -> None:
    build(tmp_path, rows={"123456": record(baseline=8000, passed=1, run_id=None)})
    report = arm(tmp_path)
    assert report[0].startswith("123456:")


def test_an_unreadable_document_is_ignored(tmp_path: Path) -> None:
    build(tmp_path, text="124928")
    assert arm(tmp_path) == []


def test_a_missing_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []
