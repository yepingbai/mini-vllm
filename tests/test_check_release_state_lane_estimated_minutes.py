"""A lane that quotes an estimate quotes a positive number of minutes."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_lane_quotes_a_positive_estimate_unbound as arm,
)


def build(
    tmp_path: Path,
    files: dict[str, object] | None = None,
    run_id: str = "192742",
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "lane_p1.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if files is None:
        files = {"lane_p1.json": {"estimated_minutes": 25}}
    for name, doc in files.items():
        (base / name).write_text(
            doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8"
        )
    return tmp_path


def test_a_positive_estimate_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_one_minute_is_clean(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"estimated_minutes": 1}})
    assert arm(tmp_path) == []


def test_a_fraction_is_clean(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"estimated_minutes": 0.5}})
    assert arm(tmp_path) == []


def test_zero_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"estimated_minutes": 0}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p1.json" in report[0]
    assert "no time at all" in report[0]


def test_a_negative_estimate_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"estimated_minutes": -5}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "no time at all" in report[0]


def test_a_quoted_estimate_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"estimated_minutes": "25"}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "str '25'" in report[0]


def test_a_worded_estimate_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"estimated_minutes": "about half an hour"}})
    assert len(arm(tmp_path)) == 1


def test_a_boolean_estimate_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"estimated_minutes": True}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "bool" in report[0]


def test_a_null_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"estimated_minutes": None}})
    assert len(arm(tmp_path)) == 1


def test_a_missing_field_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"lane": "L1"}})
    assert arm(tmp_path) == []


def test_each_lane_file_is_read(tmp_path: Path) -> None:
    build(
        tmp_path,
        {
            "lane_p1.json": {"estimated_minutes": 20},
            "lane_p2.json": {"estimated_minutes": 0},
            "lane_p3.json": {"estimated_minutes": 30},
            "lane_p4.json": {"estimated_minutes": -1},
        },
    )
    report = arm(tmp_path)
    assert len(report) == 2
    assert any("lane_p2.json" in item for item in report)
    assert any("lane_p4.json" in item for item in report)


def test_the_report_carries_the_run_dir(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"estimated_minutes": 0}}, run_id="900123")
    assert "gates/900123/lane_p1.json" in arm(tmp_path)[0]


def test_an_unreadable_filing_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_a_non_object_filing_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": ["estimated_minutes"]})
    assert arm(tmp_path) == []


def test_no_gates_dir_is_clean(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results").mkdir(parents=True)
    assert arm(tmp_path) == []
