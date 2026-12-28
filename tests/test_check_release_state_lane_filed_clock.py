"""Every lane clock the decision records is a time of day."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _a_lane_filed_clock_is_a_time_of_day_unbound as arm

RUN = "190211"


def build(tmp_path: Path, table: object = None, run_id: str = RUN) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    doc: dict[str, object] = {"cycle": run_id}
    if table is not None:
        doc["filed_clocks"] = table
    (base / "proposals_decision.json").write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def test_a_table_of_clocks_is_clean(tmp_path: Path) -> None:
    build(tmp_path, {"lane1": "19:02:11", "lane2": "19:03:40"})
    assert arm(tmp_path) == []


def test_a_midnight_clock_is_clean(tmp_path: Path) -> None:
    build(tmp_path, {"lane1": "00:00:00", "lane2": "23:59:59"})
    assert arm(tmp_path) == []


def test_an_object_with_path_and_mtime_is_clean(tmp_path: Path) -> None:
    build(
        tmp_path,
        {"laneA": {"path": "dsh_output/190211/laneA/proposal.json", "mtime": "19:05:00"}},
    )
    assert arm(tmp_path) == []


def test_a_null_value_is_clean(tmp_path: Path) -> None:
    build(tmp_path, {"lane1": None})
    assert arm(tmp_path) == []


def test_a_blank_value_is_clean(tmp_path: Path) -> None:
    build(tmp_path, {"lane1": "   "})
    assert arm(tmp_path) == []


def test_a_decision_with_no_table_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_table_that_is_not_an_object_is_clean(tmp_path: Path) -> None:
    build(tmp_path, ["19:02:11"])
    assert arm(tmp_path) == []


def test_a_date_stamp_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane1": "2026-12-28T19:02:11"})
    bad = arm(tmp_path)
    assert len(bad) == 1 and "lane1" in bad[0]


def test_a_clock_without_seconds_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane1": "19:02"})
    assert len(arm(tmp_path)) == 1


def test_an_out_of_range_hour_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane1": "25:00:00"})
    assert len(arm(tmp_path)) == 1


def test_an_out_of_range_minute_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane1": "19:60:00"})
    assert len(arm(tmp_path)) == 1


def test_a_number_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"lane1": 190211})
    bad = arm(tmp_path)
    assert len(bad) == 1 and "neither a clock" in bad[0]


def test_an_object_without_a_path_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"laneA": {"mtime": "19:05:00"}})
    bad = arm(tmp_path)
    assert len(bad) == 1 and "names no proposal file" in bad[0]


def test_an_object_with_a_bad_mtime_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, {"laneA": {"path": "dsh_output/x/proposal.json", "mtime": "noon"}})
    bad = arm(tmp_path)
    assert len(bad) == 1 and "not a time of day" in bad[0]


def test_the_report_names_the_round_and_the_lane(tmp_path: Path) -> None:
    build(tmp_path, {"laneZ": "later"})
    bad = arm(tmp_path)
    assert len(bad) == 1 and bad[0].startswith(f"{RUN} ") and "laneZ" in bad[0]
