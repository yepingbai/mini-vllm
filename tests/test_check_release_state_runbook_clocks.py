"""A runbook section's stated clock must pass its own time-box.

Measured: 59 sections state a construction clock, the T+6 deadline is six minutes
after the start in all 59, and all 59 state 盒内 over a commit inside the window.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

SHA = "1234abcd"


def _runbook(root, text):
    d = Path(root) / "docs"
    d.mkdir(parents=True, exist_ok=True)
    (d / "CYCLE_RUNBOOK.md").write_text(text)


def _section(number, run, commit="05:08:01", start="05:03:06",
             deadline="05:09:06", verdict="盒内"):
    return (f"## {number} Cycle {run} (tooling): x\n\n"
            f"**计数。** 施工 `{SHA}` 于 {commit}（起 {start}，T+6 {deadline}，{verdict}）\n\n")


def test_a_commit_inside_its_box_is_green(tmp_path):
    _runbook(tmp_path, _section("7.1", "050306"))
    assert crs._runbook_clock_claim_unbound(tmp_path) == []


def test_a_commit_on_the_deadline_is_green(tmp_path):
    _runbook(tmp_path, _section("7.2", "050307", commit="05:09:06"))
    assert crs._runbook_clock_claim_unbound(tmp_path) == []


def test_a_commit_one_second_past_the_deadline_still_saying_in_box_is_red(tmp_path):
    _runbook(tmp_path, _section("7.3", "050308", commit="05:09:07"))
    bad = crs._runbook_clock_claim_unbound(tmp_path)
    assert len(bad) == 1 and "§7.3" in bad[0] and "盒内" in bad[0]


def test_a_deadline_that_is_not_six_minutes_after_the_start_is_red(tmp_path):
    _runbook(tmp_path, _section("7.4", "050309", deadline="05:11:06"))
    bad = crs._runbook_clock_claim_unbound(tmp_path)
    assert len(bad) == 1 and "six minutes" in bad[0]


def test_a_commit_stated_before_the_box_opens_is_red(tmp_path):
    _runbook(tmp_path, _section("7.5", "050310", commit="05:01:00"))
    bad = crs._runbook_clock_claim_unbound(tmp_path)
    assert len(bad) == 1 and "before the box opens" in bad[0]


def test_a_timeout_commit_past_the_deadline_is_not_judged_for_containment(tmp_path):
    _runbook(tmp_path, _section("7.6", "050311", commit="05:14:00", verdict="超时"))
    assert crs._runbook_clock_claim_unbound(tmp_path) == []


def test_a_timeout_verdict_still_needs_a_six_minute_deadline(tmp_path):
    _runbook(tmp_path, _section("7.7", "050312", commit="05:14:00",
                                verdict="超时", deadline="05:10:06"))
    bad = crs._runbook_clock_claim_unbound(tmp_path)
    assert len(bad) == 1 and "six minutes" in bad[0]


def test_a_clock_with_no_verdict_is_red(tmp_path):
    _runbook(tmp_path, _section("7.8", "050313", verdict=""))
    bad = crs._runbook_clock_claim_unbound(tmp_path)
    assert len(bad) == 1 and "no verdict" in bad[0]


def test_a_section_without_a_clock_is_not_judged(tmp_path):
    _runbook(tmp_path, "## 7.9 Cycle 050314 (tooling): x\n\n这一轮只加了一条臂。\n\n")
    assert crs._runbook_clock_claim_unbound(tmp_path) == []


def test_a_missing_runbook_is_green(tmp_path):
    assert crs._runbook_clock_claim_unbound(tmp_path) == []


def test_every_bad_section_is_named(tmp_path):
    first = _section("7.10", "050315", commit="05:20:00")
    second = _section("7.11", "050316", deadline="05:19:06")
    _runbook(tmp_path, first + second)
    bad = crs._runbook_clock_claim_unbound(tmp_path)
    assert len(bad) == 2 and "§7.10" in bad[0] and "§7.11" in bad[1]


def test_the_box_survives_midnight(tmp_path):
    _runbook(tmp_path, _section("7.12", "235900", commit="00:00:30",
                                start="23:58:06", deadline="00:04:06"))
    assert crs._runbook_clock_claim_unbound(tmp_path) == []


def test_a_midnight_commit_before_the_start_is_red(tmp_path):
    _runbook(tmp_path, _section("7.13", "235901", commit="23:57:00",
                                start="23:58:06", deadline="00:04:06"))
    bad = crs._runbook_clock_claim_unbound(tmp_path)
    assert len(bad) == 1 and "before the box opens" in bad[0]


def test_a_section_without_a_run_id_is_still_judged(tmp_path):
    _runbook(tmp_path, "## 7.14 旧的一节\n\n施工 `" + SHA + "` 于 05:20:00"
                       "（起 05:03:06，T+6 05:09:06，盒内）\n\n")
    bad = crs._runbook_clock_claim_unbound(tmp_path)
    assert len(bad) == 1 and "§7.14" in bad[0]


def test_the_real_archive_is_green():
    assert crs._runbook_clock_claim_unbound(ROOT) == []
