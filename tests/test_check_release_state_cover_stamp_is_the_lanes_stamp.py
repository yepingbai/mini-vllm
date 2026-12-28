"""Tests for the cover-stamp arm: one filing act, one clock."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._a_cover_stamp_is_the_stamp_its_lanes_filed_under_unbound

STAMP = "2026-12-29T03:06:18+08:00"


def write_cover(root: Path, run_id: str, doc: object) -> Path:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    path = gates / "proposals.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def lane(proposal_id: str, stamp: object = STAMP) -> dict:
    body = {"id": proposal_id, "title": "t", "one_variable": True}
    if stamp is not None:
        body["filed_at"] = stamp
    return body


def cover(*lanes: dict, stamp: object = STAMP) -> dict:
    body = {"cycle": "030618", "branch": "bench-dev-improved-030618-agent1"}
    if stamp is not None:
        body["filed_at"] = stamp
    body["proposals"] = list(lanes)
    return body


def test_lanes_repeating_the_cover_stamp_are_silent(tmp_path: Path) -> None:
    write_cover(tmp_path, "030618", cover(lane("030618-p1"), lane("030618-p2")))
    assert arm(tmp_path) == []


def test_one_lane_with_another_stamp_is_reported(tmp_path: Path) -> None:
    write_cover(tmp_path, "030618", cover(lane("030618-p1"),
                                           lane("030618-p2", "2026-12-29T03:06:20+08:00")))
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "030618-p2" in bad[0]
    assert "03:06:20" in bad[0]
    assert "03:06:18" in bad[0]


def test_the_grandfathered_round_is_skipped(tmp_path: Path) -> None:
    write_cover(tmp_path, "034305", cover(lane("034305-p1", "2026-12-29T03:06:20+08:00")))
    assert arm(tmp_path) == []


def test_a_missing_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_cover_without_a_stamp_is_not_judged(tmp_path: Path) -> None:
    write_cover(tmp_path, "030618", cover(lane("030618-p1", "2026-12-29T03:06:20+08:00"),
                                          stamp=None))
    assert arm(tmp_path) == []


def test_a_blank_cover_stamp_is_not_judged(tmp_path: Path) -> None:
    write_cover(tmp_path, "030618", cover(lane("030618-p1", "2026-12-29T03:06:20+08:00"),
                                          stamp="   "))
    assert arm(tmp_path) == []


def test_a_non_string_cover_stamp_is_not_judged(tmp_path: Path) -> None:
    write_cover(tmp_path, "030618", cover(lane("030618-p1", "2026-12-29T03:06:20+08:00"),
                                          stamp=20261229))
    assert arm(tmp_path) == []


def test_a_lane_without_a_stamp_is_not_judged(tmp_path: Path) -> None:
    write_cover(tmp_path, "030618", cover(lane("030618-p1", None)))
    assert arm(tmp_path) == []


def test_a_non_string_lane_stamp_is_not_judged(tmp_path: Path) -> None:
    write_cover(tmp_path, "030618", cover(lane("030618-p1", 20261229)))
    assert arm(tmp_path) == []


def test_a_prose_proposals_file_is_not_judged(tmp_path: Path) -> None:
    write_cover(tmp_path, "030618", {"cycle": "030618", "filed_at": STAMP,
                                     "proposals": "p1: something; p2: something else"})
    assert arm(tmp_path) == []


def test_a_lane_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    write_cover(tmp_path, "030618", {"cycle": "030618", "filed_at": STAMP,
                                     "proposals": ["030618-p1", None, 7]})
    assert arm(tmp_path) == []


def test_every_lane_that_disagrees_is_reported(tmp_path: Path) -> None:
    write_cover(tmp_path, "030618", cover(lane("030618-p1", "2026-12-29T03:06:20+08:00"),
                                          lane("030618-p2", "2026-12-29T03:06:21+08:00")))
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert all("proposals.json" in line for line in bad)


def test_surrounding_whitespace_is_the_same_stamp(tmp_path: Path) -> None:
    write_cover(tmp_path, "030618", cover(lane("030618-p1", "  " + STAMP + " ")))
    assert arm(tmp_path) == []


def test_one_instant_spelled_differently_is_reported(tmp_path: Path) -> None:
    write_cover(tmp_path, "030618", cover(lane("030618-p1", "2026-12-28T19:06:18+00:00")))
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "two clocks" in bad[0]


def test_an_unreadable_file_is_not_judged(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "030618"
    gates.mkdir(parents=True)
    (gates / "proposals.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_real_archive_reports_nothing() -> None:
    assert arm(ROOT) == []


def test_the_arm_is_wired_into_the_report() -> None:
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "bad_a_cover_stamp_is_the_stamp_its_lanes_filed_under = " in source
    assert "a proposals cover files the round at a different stamp" in source


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
