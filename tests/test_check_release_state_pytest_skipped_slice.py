"""A pytest record cited as the round's slice reports no skipped tests."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_pytest_slice_reported_no_skipped_tests_unbound as arm,
)


def record(
    skipped: object = 0,
    run_id: object = "104820",
    passed: object = 8000,
    failed: object = 0,
) -> dict[str, object]:
    row: dict[str, object] = {"passed": passed, "failed": failed}
    if skipped is not None:
        row["skipped"] = skipped
    if run_id is not None:
        row["run_id"] = run_id
    return row


def build(tmp_path: Path, rows: dict[str, object] | None = None, text: str | None = None) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates"
    base.mkdir(parents=True, exist_ok=True)
    if rows is None:
        rows = {"104820": record()}
    for name, body in rows.items():
        target = base / name
        target.mkdir(parents=True, exist_ok=True)
        if isinstance(body, str):
            (target / "pytest.json").write_text(body, encoding="utf-8")
        else:
            (target / "pytest.json").write_text(json.dumps(body), encoding="utf-8")
    if text is not None:
        target = base / text
        target.mkdir(parents=True, exist_ok=True)
        (target / "pytest.json").write_text("{not json", encoding="utf-8")
    return tmp_path


def test_a_clean_slice_is_accepted(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_zero_skipped_is_accepted(tmp_path: Path) -> None:
    build(tmp_path, rows={"104820": record(skipped=0)})
    assert arm(tmp_path) == []


def test_one_skipped_test_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, rows={"104820": record(skipped=1)})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "skipped 1 test(s)" in report[0]


def test_negative_skipped_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, rows={"104820": record(skipped=-2)})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "skipped -2 test(s)" in report[0]


def test_a_missing_skipped_count_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rows={"104820": record(skipped=None)})
    assert arm(tmp_path) == []


def test_a_boolean_skipped_count_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rows={"104820": record(skipped=True)})
    assert arm(tmp_path) == []


def test_a_float_skipped_count_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rows={"104820": record(skipped=2.0)})
    assert arm(tmp_path) == []


def test_a_string_skipped_count_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, rows={"104820": record(skipped="3")})
    assert arm(tmp_path) == []


def test_the_run_id_names_the_record(tmp_path: Path) -> None:
    build(tmp_path, rows={"old": record(skipped=4, run_id="092333")})
    report = arm(tmp_path)
    assert len(report) == 1
    assert report[0].startswith("092333:")


def test_the_directory_names_a_record_without_a_run_id(tmp_path: Path) -> None:
    build(tmp_path, rows={"091111": record(skipped=4, run_id=None)})
    report = arm(tmp_path)
    assert len(report) == 1
    assert report[0].startswith("091111:")


def test_two_skipping_records_are_both_reported(tmp_path: Path) -> None:
    build(
        tmp_path,
        rows={"104820": record(skipped=1), "104821": record(skipped=7)},
    )
    report = arm(tmp_path)
    assert len(report) == 2
    assert all("skipped" in line for line in report)


def test_a_document_that_is_not_an_object_is_ignored(tmp_path: Path) -> None:
    build(tmp_path, rows={"104820": "[1, 2, 3]"})
    assert arm(tmp_path) == []


def test_an_unreadable_document_is_ignored(tmp_path: Path) -> None:
    build(tmp_path, text="104822")
    assert arm(tmp_path) == []


def test_a_missing_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_only_pytest_records_are_read(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "104820"
    base.mkdir(parents=True)
    (base / "proposals.json").write_text(json.dumps({"skipped": 9}), encoding="utf-8")
    assert arm(tmp_path) == []
