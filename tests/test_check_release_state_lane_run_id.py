"""A lane filing that states its run states the round it was filed in."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_lane_files_under_the_round_that_holds_it_unbound as arm,
)


def build(
    tmp_path: Path,
    files: dict[str, object] | None = None,
    run_id: str = "000747",
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "lane_p1.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if files is None:
        files = {"lane_p1.json": {"run_id": run_id, "note": "read-only probe"}}
    for name, doc in files.items():
        (base / name).write_text(
            doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8"
        )
    return tmp_path


def test_a_stamp_that_names_its_own_round_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_no_stamp_at_all_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"note": "read-only probe"}})
    assert arm(tmp_path) == []


def test_a_non_text_stamp_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"run_id": 747}})
    assert arm(tmp_path) == []


def test_a_null_stamp_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"run_id": None}})
    assert arm(tmp_path) == []


def test_a_stamp_from_another_round_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"run_id": "233333"}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p1.json" in report[0]
    assert "233333" in report[0]
    assert "000747" in report[0]


def test_a_blank_stamp_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"run_id": ""}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "names nothing" in report[0]


def test_a_whitespace_only_stamp_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"run_id": "   "}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "names nothing" in report[0]


def test_a_padded_stamp_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"run_id": " 000747 "}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "whitespace to trim" in report[0]


def test_a_padded_stamp_is_flagged_even_when_it_names_the_round(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"run_id": "000747\n"}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "whitespace to trim" in report[0]


def test_every_filing_of_a_round_is_read(tmp_path: Path) -> None:
    build(
        tmp_path,
        {
            "lane_p1.json": {"run_id": "000747"},
            "lane_p2.json": {"run_id": "233333"},
            "lane_p3.json": {"run_id": "000747"},
            "lane_p4.json": {"run_id": "215206"},
        },
    )
    report = arm(tmp_path)
    assert len(report) == 2
    assert "lane_p2.json" in report[0]
    assert "lane_p4.json" in report[1]


def test_a_clean_round_says_nothing_about_its_siblings(tmp_path: Path) -> None:
    build(
        tmp_path,
        {
            "lane_p1.json": {"run_id": "000747"},
            "lane_p2.json": {"run_id": "000747"},
        },
    )
    assert arm(tmp_path) == []


def test_the_report_names_the_stamp_and_the_path(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"run_id": "222541"}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "states run '222541'" in report[0]
    assert "filed '000747'" in report[0]


def test_a_file_that_is_not_json_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": ["run_id", "000747"]})
    assert arm(tmp_path) == []


def test_a_tree_without_gate_directories_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []
