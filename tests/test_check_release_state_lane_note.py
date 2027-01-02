"""A lane that files a note files words in it."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _a_lane_s_note_says_something_unbound as arm


def build(
    tmp_path: Path,
    files: dict[str, object] | None = None,
    run_id: str = "203945",
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "lane_p1.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if files is None:
        files = {"lane_p1.json": {"note": "reported 2.95 was the KV-gather item"}}
    for name, doc in files.items():
        (base / name).write_text(
            doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8"
        )
    return tmp_path


def test_a_stated_note_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_one_word_note_is_clean(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"note": "measured"}})
    assert arm(tmp_path) == []


def test_an_empty_note_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"note": ""}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p1.json" in report[0]
    assert "says nothing" in report[0]


def test_a_blank_note_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"note": "   "}})
    assert len(arm(tmp_path)) == 1


def test_a_trailing_space_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"note": "measured "}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "whitespace to trim" in report[0]


def test_a_leading_space_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"note": " measured"}})
    assert len(arm(tmp_path)) == 1


def test_a_newline_padded_note_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"note": "measured\n"}})
    assert len(arm(tmp_path)) == 1


def test_a_missing_field_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"lane": "L1"}})
    assert arm(tmp_path) == []


def test_a_list_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"note": ["measured"]}})
    assert arm(tmp_path) == []


def test_a_null_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"note": None}})
    assert arm(tmp_path) == []


def test_each_lane_file_is_read(tmp_path: Path) -> None:
    build(
        tmp_path,
        {
            "lane_p1.json": {"note": "a"},
            "lane_p2.json": {"note": ""},
            "lane_p3.json": {"note": "b"},
            "lane_p4.json": {"note": " "},
        },
    )
    report = arm(tmp_path)
    assert len(report) == 2
    assert any("lane_p2.json" in item for item in report)
    assert any("lane_p4.json" in item for item in report)


def test_the_report_carries_the_run_dir(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"note": ""}}, run_id="900123")
    assert "gates/900123/lane_p1.json" in arm(tmp_path)[0]


def test_an_unreadable_filing_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_a_non_object_filing_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": ["note"]})
    assert arm(tmp_path) == []


def test_no_gates_dir_is_clean(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results").mkdir(parents=True)
    assert arm(tmp_path) == []
