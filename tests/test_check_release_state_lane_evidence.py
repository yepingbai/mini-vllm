"""A lane that files evidence files something in it."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_lane_files_the_evidence_it_stands_on_unbound as arm,
)


def build(
    tmp_path: Path,
    files: dict[str, object] | None = None,
    run_id: str = "164238",
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "lane_p1.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if files is None:
        files = {"lane_p1.json": {"evidence": ["gates/155937/pytest.json"]}}
    for name, doc in files.items():
        (base / name).write_text(
            doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8"
        )
    return tmp_path


def test_a_list_of_receipts_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_single_string_receipt_is_clean(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"evidence": "gates/155937/pytest.json"}})
    assert arm(tmp_path) == []


def test_an_object_of_receipts_is_clean(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"evidence": {"pytest": "gates/155937/pytest.json"}}})
    assert arm(tmp_path) == []


def test_an_empty_list_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"evidence": []}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p1.json" in report[0]
    assert "empty list" in report[0]


def test_an_empty_object_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"evidence": {}}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "empty dict" in report[0]


def test_an_empty_string_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"evidence": ""}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "empty string" in report[0]


def test_a_blank_string_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"evidence": "   \t"}})
    assert len(arm(tmp_path)) == 1


def test_a_missing_field_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"lane": "L1"}})
    assert arm(tmp_path) == []


def test_another_type_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"evidence": 0}})
    assert arm(tmp_path) == []


def test_a_null_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"evidence": None}})
    assert arm(tmp_path) == []


def test_each_lane_file_is_read(tmp_path: Path) -> None:
    build(
        tmp_path,
        {
            "lane_p1.json": {"evidence": ["a"]},
            "lane_p2.json": {"evidence": []},
            "lane_p3.json": {"evidence": {"a": 1}},
            "lane_p4.json": {"evidence": ""},
        },
    )
    report = arm(tmp_path)
    assert len(report) == 2
    assert any("lane_p2.json" in item for item in report)
    assert any("lane_p4.json" in item for item in report)


def test_the_report_carries_the_run_dir(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"evidence": []}}, run_id="900123")
    report = arm(tmp_path)
    assert "gates/900123/lane_p1.json" in report[0]


def test_an_unreadable_filing_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_a_non_object_filing_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": ["evidence"]})
    assert arm(tmp_path) == []


def test_no_gates_dir_is_clean(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results").mkdir(parents=True)
    assert arm(tmp_path) == []
