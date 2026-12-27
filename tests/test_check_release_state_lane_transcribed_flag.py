"""A filing that carries a transcription note marks itself transcribed."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_lane_s_transcription_note_says_it_was_transcribed_unbound as arm,
)


def build(
    tmp_path: Path,
    files: dict[str, object] | None = None,
    run_id: str = "233333",
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "lane_p1.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if files is None:
        files = {
            "lane_p1.json": {
                "transcribed": True,
                "transcription_note": "TL digest of the filed lane.",
            }
        }
    for name, doc in files.items():
        (base / name).write_text(
            doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8"
        )
    return tmp_path


def test_a_note_with_the_flag_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_flag_alone_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"transcribed": True}})
    assert arm(tmp_path) == []


def test_a_false_flag_without_a_note_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"transcribed": False}})
    assert arm(tmp_path) == []


def test_a_missing_flag_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"transcription_note": "TL digest of the filed lane."}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p1.json" in report[0]
    assert "None" in report[0]


def test_a_false_flag_is_flagged(tmp_path: Path) -> None:
    build(
        tmp_path,
        {"lane_p1.json": {"transcribed": False, "transcription_note": "TL digest."}},
    )
    report = arm(tmp_path)
    assert len(report) == 1
    assert "False" in report[0]


def test_a_string_flag_is_flagged(tmp_path: Path) -> None:
    build(
        tmp_path,
        {"lane_p1.json": {"transcribed": "yes", "transcription_note": "TL digest."}},
    )
    assert len(arm(tmp_path)) == 1


def test_a_null_flag_is_flagged(tmp_path: Path) -> None:
    build(
        tmp_path,
        {"lane_p1.json": {"transcribed": None, "transcription_note": "TL digest."}},
    )
    assert len(arm(tmp_path)) == 1


def test_a_blank_note_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"transcribed": False, "transcription_note": "   "}})
    assert arm(tmp_path) == []


def test_an_empty_note_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"transcribed": False, "transcription_note": ""}})
    assert arm(tmp_path) == []


def test_a_non_text_note_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"transcription_note": ["TL digest"]}})
    assert arm(tmp_path) == []


def test_each_lane_file_is_read(tmp_path: Path) -> None:
    build(
        tmp_path,
        {
            "lane_p1.json": {"transcribed": True, "transcription_note": "TL digest."},
            "lane_p2.json": {"transcription_note": "TL digest."},
            "lane_p3.json": {"transcribed": True, "transcription_note": "TL digest."},
            "lane_p4.json": {"transcribed": False, "transcription_note": "TL digest."},
        },
    )
    report = arm(tmp_path)
    assert len(report) == 2
    assert any("lane_p2.json" in item for item in report)
    assert any("lane_p4.json" in item for item in report)


def test_the_report_carries_the_run_dir(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"transcription_note": "TL digest."}}, run_id="900123")
    assert "gates/900123/lane_p1.json" in arm(tmp_path)[0]


def test_an_unreadable_filing_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_a_non_object_filing_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": ["transcribed"]})
    assert arm(tmp_path) == []


def test_no_gates_dir_is_clean(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results").mkdir(parents=True)
    assert arm(tmp_path) == []
