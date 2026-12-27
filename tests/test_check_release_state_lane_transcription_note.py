"""A lane that files a transcription says whose words it transcribed."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_lane_s_transcription_names_whose_words_they_are_unbound as arm,
)


def build(
    tmp_path: Path,
    files: dict[str, object] | None = None,
    run_id: str = "222541",
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "lane_p1.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if files is None:
        files = {"lane_p1.json": {"transcription_note": "TL digest of the filed lane."}}
    for name, doc in files.items():
        (base / name).write_text(
            doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8"
        )
    return tmp_path


def test_a_named_transcription_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_longer_digest_is_clean(tmp_path: Path) -> None:
    build(
        tmp_path,
        {"lane_p1.json": {"transcription_note": "TL digest of the filed lane: id, variable and ceiling are as filed."}},
    )
    assert arm(tmp_path) == []


def test_a_leading_space_is_read_trimmed(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"transcription_note": "  TL digest of the filed lane."}})
    assert arm(tmp_path) == []


def test_an_unnamed_note_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"transcription_note": "the lane proposes a pow2 pad."}})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p1.json" in report[0]
    assert "does not open by naming" in report[0]


def test_an_empty_note_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"transcription_note": ""}})
    assert len(arm(tmp_path)) == 1


def test_a_blank_note_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"transcription_note": "   "}})
    assert len(arm(tmp_path)) == 1


def test_a_lowercase_marker_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"transcription_note": "tl digest of the filed lane."}})
    assert len(arm(tmp_path)) == 1


def test_a_marker_later_in_the_note_is_flagged(tmp_path: Path) -> None:
    build(
        tmp_path,
        {"lane_p1.json": {"transcription_note": "id and ceiling as filed; this is a TL digest."}},
    )
    assert len(arm(tmp_path)) == 1


def test_a_missing_field_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"lane": "L1"}})
    assert arm(tmp_path) == []


def test_a_non_text_value_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"transcription_note": ["TL digest"]}})
    assert arm(tmp_path) == []


def test_a_null_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"transcription_note": None}})
    assert arm(tmp_path) == []


def test_each_lane_file_is_read(tmp_path: Path) -> None:
    build(
        tmp_path,
        {
            "lane_p1.json": {"transcription_note": "TL digest of the filed lane."},
            "lane_p2.json": {"transcription_note": "prose with no marker"},
            "lane_p3.json": {"transcription_note": "TL digest of a correction."},
            "lane_p4.json": {"transcription_note": ""},
        },
    )
    report = arm(tmp_path)
    assert len(report) == 2
    assert any("lane_p2.json" in item for item in report)
    assert any("lane_p4.json" in item for item in report)


def test_the_report_carries_the_run_dir(tmp_path: Path) -> None:
    build(tmp_path, {"lane_p1.json": {"transcription_note": ""}}, run_id="900123")
    assert "gates/900123/lane_p1.json" in arm(tmp_path)[0]


def test_an_unreadable_filing_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_no_gates_dir_is_clean(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results").mkdir(parents=True)
    assert arm(tmp_path) == []
