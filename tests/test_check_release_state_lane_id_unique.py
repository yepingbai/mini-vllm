"""A lane's id names one filing in the archive."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_lane_id_names_one_filing_in_the_archive_unbound as arm,
)


def build(
    tmp_path: Path,
    files: dict[str, object] | None = None,
    run_id: str = "012432",
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "lane_p1.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if files is None:
        files = {"lane_p1.json": {"id": "012432-p1"}}
    for name, doc in files.items():
        (base / name).write_text(
            doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8"
        )
    return tmp_path


def test_one_filing_one_id_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_two_filings_two_ids_is_clean(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"id": "012432-p1"}, "lane_p2.json": {"id": "012432-p2"}})
    assert arm(tmp_path) == []


def test_a_filing_without_an_id_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"note": "no id here"}})
    assert arm(tmp_path) == []


def test_a_blank_id_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"id": "   "}})
    assert arm(tmp_path) == []


def test_a_non_text_id_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"id": 12432}})
    assert arm(tmp_path) == []


def test_two_filings_under_one_id_are_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"id": "012432-p1"}, "lane_p2.json": {"id": "012432-p1"}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p2.json" in report[0]
    assert "lane_p1.json" in report[0]


def test_the_report_names_the_shared_id(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"id": "012432-p1"}, "lane_p2.json": {"id": "012432-p1"}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "'012432-p1'" in report[0]


def test_an_id_is_read_across_two_rounds(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"id": "012432-p1"}})
    other = tmp_path / "benchmarks" / "results" / "gates" / "004459"
    other.mkdir(parents=True, exist_ok=True)
    (other / "lane_p1.json").write_text(json.dumps({"id": "012432-p1"}), encoding="utf-8")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "004459/lane_p1.json" in report[0]


def test_a_padded_id_still_collides(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"id": "012432-p1"}, "lane_p2.json": {"id": " 012432-p1 "}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p2.json" in report[0]


def test_the_first_filing_keeps_the_name(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"id": "012432-p1"}, "lane_p2.json": {"id": "012432-p1"}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "012432/lane_p1.json" in report[0]


def test_three_filings_under_one_id_report_the_later_two(tmp_path: Path) -> None:
    build(
        tmp_path,
        {
            "lane_p1.json": {"id": "012432-p1"},
            "lane_p2.json": {"id": "012432-p1"},
            "lane_p3.json": {"id": "012432-p1"},
        },
    )
    report = arm(tmp_path)
    assert len(report) == 2
    assert "lane_p2.json" in report[0]
    assert "lane_p3.json" in report[1]


def test_a_file_that_is_not_json_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": ["012432-p1"]})
    assert arm(tmp_path) == []


def test_an_id_used_once_in_each_round_is_clean(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"id": "012432-p1"}})
    other = tmp_path / "benchmarks" / "results" / "gates" / "004459"
    other.mkdir(parents=True, exist_ok=True)
    (other / "lane_p1.json").write_text(json.dumps({"id": "004459-p1"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_tree_without_gate_directories_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []
