"""A round's timebox note states the clock difference its own clocks give."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_rule7_note_timebox_is_the_clock_difference_it_states_unbound as arm,
)

RUN = "212251"


def build(tmp_path: Path, note: object = None, run_id: str = RUN) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    doc: dict[str, object] = {"cycle": run_id}
    if note is not None:
        doc["rule7_note"] = note
    (base / "no_gate.json").write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def test_a_note_that_agrees_with_its_clocks_is_clean(tmp_path: Path) -> None:
    build(tmp_path, "T0 13:22:40. committed at 13:28:27 = T+5:47, inside the T+6 box.")
    assert arm(tmp_path) == []


def test_a_note_landing_exactly_on_six_minutes_is_clean(tmp_path: Path) -> None:
    build(tmp_path, "T0 10:00:00. committed at 10:06:00 = T+6:00, inside the T+6 box.")
    assert arm(tmp_path) == []


def test_a_note_that_does_not_claim_the_box_is_clean(tmp_path: Path) -> None:
    build(tmp_path, "T0 10:00:00. committed at 10:09:30 = T+9:30.")
    assert arm(tmp_path) == []


def test_a_fast_construction_is_clean(tmp_path: Path) -> None:
    build(tmp_path, "T0 09:15:05. committed at 09:15:06 = T+0:01, inside the T+6 box.")
    assert arm(tmp_path) == []


def test_a_clock_that_wraps_past_midnight_is_clean(tmp_path: Path) -> None:
    build(tmp_path, "T0 23:58:30. committed at 00:01:00 = T+2:30, inside the T+6 box.")
    assert arm(tmp_path) == []


def test_a_stated_offset_above_the_difference_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, "T0 13:22:40. committed at 13:25:00 = T+5:47, inside the T+6 box.")
    bad = arm(tmp_path)
    assert len(bad) == 1 and "2:20 apart" in bad[0]


def test_a_stated_offset_below_the_difference_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, "T0 13:22:40. committed at 13:30:27 = T+1:00, inside the T+6 box.")
    assert len(arm(tmp_path)) == 1


def test_a_note_above_the_box_while_claiming_it_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, "T0 10:00:00. committed at 10:08:00 = T+8:00, inside the T+6 box.")
    bad = arm(tmp_path)
    assert len(bad) == 1 and "past six minutes" in bad[0]


def test_a_placeholder_second_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, "T0 13:50:01. committed at 13:55:1x = T+5:1x, inside the T+6 box.")
    assert arm(tmp_path) == []


def test_a_clock_without_the_offset_pair_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, "T0 15:00:04. First construction commit 15:05:04 = T+5:00, in the box.")
    assert arm(tmp_path) == []


def test_a_missing_note_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_note_that_is_not_a_string_is_clean(tmp_path: Path) -> None:
    build(tmp_path, ["T0 10:00:00. committed at 10:08:00 = T+8:00"])
    assert arm(tmp_path) == []


def test_a_no_gate_that_is_not_an_object_is_clean(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / RUN
    base.mkdir(parents=True, exist_ok=True)
    (base / "no_gate.json").write_text(json.dumps(["T0 10:00:00"]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_another_round_disagreeing_with_its_clocks_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, "T0 10:00:00. committed at 10:02:00 = T+5:00.", run_id="204144")
    bad = arm(tmp_path)
    assert len(bad) == 1 and "204144" in bad[0]


def test_a_tree_with_no_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []
