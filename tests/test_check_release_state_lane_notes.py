"""A lane that files notes files words in each of them."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _a_lane_files_its_notes_as_words_unbound as arm


def build(
    tmp_path: Path,
    files: dict[str, object] | None = None,
    run_id: str = "211652",
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "lane_p1.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if files is None:
        files = {"lane_p1.json": {"notes": "counted 12 case files, none touched"}}
    for name, doc in files.items():
        (base / name).write_text(
            doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8"
        )
    return tmp_path


def test_a_string_of_notes_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_list_of_notes_is_clean(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"notes": ["a", "b", "c"]}})
    assert arm(tmp_path) == []


def test_an_empty_string_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"notes": ""}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p1.json" in report[0]
    assert "say nothing" in report[0]


def test_a_padded_string_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"notes": "measured "}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "whitespace to trim" in report[0]


def test_an_empty_list_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"notes": []}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "empty notes list" in report[0]


def test_a_blank_remark_is_flagged_with_its_index(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"notes": ["a", "  ", "c"]}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "remark 1" in report[0]
    assert "is empty" in report[0]


def test_a_padded_remark_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"notes": ["a", "b\n"]}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "remark 1" in report[0]
    assert "whitespace to trim" in report[0]


def test_two_blank_remarks_are_two_findings(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"notes": ["", "b", " "]}})
    assert len(arm(tmp_path)) == 2


def test_a_missing_field_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"lane": "L1"}})
    assert arm(tmp_path) == []


def test_a_null_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"notes": None}})
    assert arm(tmp_path) == []


def test_a_non_text_remark_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"notes": ["a", 3, None]}})
    assert arm(tmp_path) == []


def test_each_lane_file_is_read(tmp_path: Path) -> None:
    build(
        tmp_path,
        {
            "lane_p1.json": {"notes": "a"},
            "lane_p2.json": {"notes": []},
            "lane_p3.json": {"notes": ["b"]},
            "lane_p4.json": {"notes": " "},
        },
    )
    report = arm(tmp_path)
    assert len(report) == 2
    assert any("lane_p2.json" in item for item in report)
    assert any("lane_p4.json" in item for item in report)


def test_the_report_carries_the_run_dir(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"notes": ""}}, run_id="900123")
    assert "gates/900123/lane_p1.json" in arm(tmp_path)[0]


def test_an_unreadable_filing_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_no_gates_dir_is_clean(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results").mkdir(parents=True)
    assert arm(tmp_path) == []
