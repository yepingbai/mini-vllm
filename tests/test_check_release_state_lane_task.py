"""A lane that files a task files one line of work."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _a_lane_s_task_is_one_line_of_work_unbound as arm


def build(
    tmp_path: Path,
    files: dict[str, object] | None = None,
    run_id: str = "225919",
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "lane_p1.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if files is None:
        files = {"lane_p1.json": {"task": "row-stride pad sweep at M=8 over the real stream"}}
    for name, doc in files.items():
        (base / name).write_text(
            doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8"
        )
    return tmp_path


def test_a_one_line_task_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_short_task_is_clean(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"task": "archive audit"}})
    assert arm(tmp_path) == []


def test_an_empty_task_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"task": ""}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p1.json" in report[0]
    assert "names nothing" in report[0]


def test_a_blank_task_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"task": "   "}})
    assert len(arm(tmp_path)) == 1


def test_a_two_line_task_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"task": "sweep the pad\nrank the bytes"}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "more than one line" in report[0]


def test_a_carriage_return_task_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"task": "sweep\rrank"}})
    assert len(arm(tmp_path)) == 1


def test_a_trailing_space_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"task": "archive audit "}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "whitespace to trim" in report[0]


def test_a_leading_space_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"task": " archive audit"}})
    assert len(arm(tmp_path)) == 1


def test_a_missing_field_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"lane": "L1"}})
    assert arm(tmp_path) == []


def test_a_non_text_value_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"task": ["archive audit"]}})
    assert arm(tmp_path) == []


def test_a_null_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"task": None}})
    assert arm(tmp_path) == []


def test_each_lane_file_is_read(tmp_path: Path) -> None:
    build(
        tmp_path,
        {
            "lane_p1.json": {"task": "archive audit"},
            "lane_p2.json": {"task": ""},
            "lane_p3.json": {"task": "pad sweep"},
            "lane_p4.json": {"task": "a\nb"},
        },
    )
    report = arm(tmp_path)
    assert len(report) == 2
    assert any("lane_p2.json" in item for item in report)
    assert any("lane_p4.json" in item for item in report)


def test_the_report_carries_the_run_dir(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"task": ""}}, run_id="900123")
    assert "gates/900123/lane_p1.json" in arm(tmp_path)[0]


def test_an_unreadable_filing_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_no_gates_dir_is_clean(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results").mkdir(parents=True)
    assert arm(tmp_path) == []
