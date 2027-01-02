"""A decision's filing note opens with the lane count it recorded."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_filed_note_opens_with_the_lane_count_it_recorded_unbound as arm,
)

RUN = "194834"


def build(
    tmp_path: Path,
    note: object = None,
    count: object = None,
    run_id: str = RUN,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    doc: dict[str, object] = {"cycle": run_id}
    if note is not None:
        doc["filed_note"] = note
    if count is not None:
        doc["lane_count"] = count
    (base / "proposals_decision.json").write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def test_a_single_lane_note_is_clean(tmp_path: Path) -> None:
    build(tmp_path, "One lane filed before construction.", 1)
    assert arm(tmp_path) == []


def test_eight_lanes_named_in_words_is_clean(tmp_path: Path) -> None:
    build(tmp_path, "Eight read-only lanes, all filed before TL approval.", 8)
    assert arm(tmp_path) == []


def test_a_digit_count_with_a_lane_phrase_is_clean(tmp_path: Path) -> None:
    build(tmp_path, "8 份提案文件的 mtime 全部早于裁决时间。", 8)
    assert arm(tmp_path) == []


def test_a_word_that_disagrees_with_the_count_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, "Eight lanes filed before the decision.", 1)
    bad = arm(tmp_path)
    assert len(bad) == 1 and "lane_count 1" in bad[0]


def test_a_digit_that_disagrees_with_the_count_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, "3 份提案全部早于裁决落盘。", 8)
    assert len(bad := arm(tmp_path)) == 1 and "lane_count 8" in bad[0]


def test_a_round_where_no_lane_filed_is_clean(tmp_path: Path) -> None:
    build(tmp_path, "Four candidate lanes measured, none survived.", 0)
    assert arm(tmp_path) == []


def test_a_note_that_opens_without_a_count_is_clean(tmp_path: Path) -> None:
    build(tmp_path, "No lane filed: the timebox expired.", 1)
    assert arm(tmp_path) == []


def test_a_missing_note_is_clean(tmp_path: Path) -> None:
    build(tmp_path, count=2)
    assert arm(tmp_path) == []


def test_a_blank_note_is_clean(tmp_path: Path) -> None:
    build(tmp_path, "   ", 2)
    assert arm(tmp_path) == []


def test_a_note_that_is_not_a_string_is_clean(tmp_path: Path) -> None:
    build(tmp_path, ["One lane"], 2)
    assert arm(tmp_path) == []


def test_a_missing_lane_count_is_clean(tmp_path: Path) -> None:
    build(tmp_path, "One lane filed.", None)
    assert arm(tmp_path) == []


def test_a_boolean_lane_count_is_clean(tmp_path: Path) -> None:
    build(tmp_path, "One lane filed.", True)
    assert arm(tmp_path) == []


def test_a_decision_that_is_not_an_object_is_clean(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / RUN
    base.mkdir(parents=True, exist_ok=True)
    (base / "proposals_decision.json").write_text(json.dumps(["One lane"]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_only_the_round_whose_note_disagrees_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, "One lane filed.", 1)
    build(tmp_path, "Two lanes filed.", 4, run_id="190211")
    bad = arm(tmp_path)
    assert len(bad) == 1 and "190211" in bad[0]


def test_a_tree_with_no_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []
