"""Tests for the runbook start-clock arm of check_release_state."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _runbook_start_clock_unbound as arm  # noqa: E402


def _book(tmp_path: Path, sections) -> Path:
    path = tmp_path / "docs" / "CYCLE_RUNBOOK.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(sections) + "\n", encoding="utf-8")
    return tmp_path


def test_no_runbook_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_section_without_a_start_is_not_judged(tmp_path: Path) -> None:
    root = _book(tmp_path, ["## 7.1 Cycle 115511 (rejected): x", "no clock here"])
    assert arm(root) == []


def test_a_section_naming_no_run_is_not_judged(tmp_path: Path) -> None:
    root = _book(tmp_path, ["## 7.1 procedure", "起 11:55:11，盒内"])
    assert arm(root) == []


def test_exact_match_is_silent(tmp_path: Path) -> None:
    root = _book(tmp_path, ["## 7.1 Cycle 115511 (rejected): x", "施工 `abc1234` 于 11:58:00（起 11:55:11，T+6 12:01:11，盒内）"])
    assert arm(root) == []


def test_one_second_trail_is_tolerated(tmp_path: Path) -> None:
    root = _book(tmp_path, ["## 7.1 Cycle 183229 (rejected): x", "起 18:32:28，盒内"])
    assert arm(root) == []


def test_one_second_lead_is_tolerated(tmp_path: Path) -> None:
    root = _book(tmp_path, ["## 7.1 Cycle 231004 (rejected): x", "起 23:10:05，盒内"])
    assert arm(root) == []


def test_two_second_trail_is_tolerated(tmp_path: Path) -> None:
    root = _book(tmp_path, ["## 7.1 Cycle 115511 (rejected): x", "起 11:55:09，盒内"])
    assert arm(root) == []


def test_three_seconds_is_reported(tmp_path: Path) -> None:
    root = _book(tmp_path, ["## 7.1 Cycle 115511 (rejected): x", "起 11:55:08，盒内"])
    problems = arm(root)
    assert len(problems) == 1 and "is 3s from the clock" in problems[0]


def test_a_start_copied_from_the_previous_round_is_reported(tmp_path: Path) -> None:
    root = _book(tmp_path, ["## 7.1 Cycle 115511 (rejected): the round", "起 11:24:45，盒内"])
    problems = arm(root)
    assert len(problems) == 1
    assert "§7.1 (115511)" in problems[0] and "11:24:45" in problems[0]


def test_a_start_after_the_run_id_is_reported(tmp_path: Path) -> None:
    root = _book(tmp_path, ["## 7.1 Cycle 115511 (rejected): x", "起 12:05:11，盒内"])
    assert len(arm(root)) == 1


def test_the_midnight_wrap_is_measured_the_short_way(tmp_path: Path) -> None:
    """23:59:58 against run 000001 is three seconds, not nearly a day."""
    root = _book(tmp_path, ["## 7.1 Cycle 000001 (rejected): x", "起 23:59:58，盒内"])
    assert len(arm(root)) == 1


def test_one_bad_section_does_not_hide_a_good_one(tmp_path: Path) -> None:
    root = _book(tmp_path, [
        "## 7.1 Cycle 115511 (rejected): ok", "起 11:55:11，盒内",
        "## 7.2 Cycle 115512 (rejected): ok", "起 11:55:12，盒内",
    ])
    assert arm(root) == []


def test_two_bad_sections_are_both_reported(tmp_path: Path) -> None:
    root = _book(tmp_path, [
        "## 7.1 Cycle 115511 (rejected): bad", "起 10:00:00，盒内",
        "## 7.2 Cycle 115512 (rejected): bad", "起 10:00:00，盒内",
    ])
    assert len(arm(root)) == 2


def test_the_real_runbook_agrees_with_every_run_id() -> None:
    root = Path(__file__).resolve().parents[1]
    assert arm(root) == []
