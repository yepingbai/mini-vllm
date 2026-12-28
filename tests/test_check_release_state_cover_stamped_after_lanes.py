"""A filing's cover stamp cannot predate the lanes it covers."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from check_release_state import (  # noqa: E402
    _proposal_cover_is_stamped_after_the_lanes_it_covers_unbound as arm,
)


def _round(root: Path, run: str, cover=None, lanes=None, doc=None, key="proposals"):
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    if doc is None:
        body = {}
        if cover is not None:
            body["filed_at"] = cover
        if lanes is not None:
            body[key] = lanes
        doc = body
    gate.joinpath("proposals.json").write_text(json.dumps(doc), encoding="utf-8")
    return gate


def _lane(lane_id, stamp):
    return {"id": lane_id, "filed_at": stamp}


def test_cover_after_every_lane_reports_nothing(tmp_path):
    _round(
        tmp_path,
        "120000",
        "2026-12-01T10:05:00+08:00",
        [_lane("p1", "2026-12-01T10:00:00+08:00"), _lane("p2", "2026-12-01T10:04:00+08:00")],
    )
    assert arm(tmp_path) == []


def test_equal_stamps_are_allowed(tmp_path):
    _round(tmp_path, "120000", "2026-12-01T10:00:00+08:00", [_lane("p1", "2026-12-01T10:00:00+08:00")])
    assert arm(tmp_path) == []


def test_cover_before_a_lane_is_reported(tmp_path):
    _round(tmp_path, "120000", "2026-12-01T10:00:00+08:00", [_lane("p1", "2026-12-01T10:05:00+08:00")])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "120000" in bad[0]


def test_message_names_both_stamps_and_the_lane(tmp_path):
    _round(tmp_path, "120000", "2026-12-01T10:00:00+08:00", [_lane("p4", "2026-12-01T10:05:00+08:00")])
    bad = arm(tmp_path)
    assert "2026-12-01T10:00:00+08:00" in bad[0]
    assert "2026-12-01T10:05:00+08:00" in bad[0]
    assert "p4" in bad[0]


def test_only_the_latest_lane_matters(tmp_path):
    _round(
        tmp_path,
        "120000",
        "2026-12-01T10:02:00+08:00",
        [
            _lane("p1", "2026-12-01T10:00:00+08:00"),
            _lane("p2", "2026-12-01T10:05:00+08:00"),
            _lane("p3", "2026-12-01T10:01:00+08:00"),
        ],
    )
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "p2" in bad[0]
    assert "p1" not in bad[0]


def test_naive_cover_stamp_is_skipped(tmp_path):
    _round(tmp_path, "120000", "2026-12-01T10:00:00", [_lane("p1", "2026-12-01T10:05:00+08:00")])
    assert arm(tmp_path) == []


def test_naive_lane_stamp_is_skipped(tmp_path):
    _round(
        tmp_path,
        "120000",
        "2026-12-01T10:02:00+08:00",
        [_lane("p1", "2026-12-01T10:30:00"), _lane("p2", "2026-12-01T10:01:00+08:00")],
    )
    assert arm(tmp_path) == []


def test_unparseable_cover_stamp_is_skipped(tmp_path):
    _round(tmp_path, "120000", "ten past", [_lane("p1", "2026-12-01T10:05:00+08:00")])
    assert arm(tmp_path) == []


def test_unparseable_lane_stamp_is_skipped(tmp_path):
    _round(tmp_path, "120000", "2026-12-01T10:02:00+08:00", [_lane("p1", "not a stamp")])
    assert arm(tmp_path) == []


def test_missing_cover_stamp_is_skipped(tmp_path):
    _round(tmp_path, "120000", None, [_lane("p1", "2026-12-01T10:05:00+08:00")])
    assert arm(tmp_path) == []


def test_filing_without_lanes_is_skipped(tmp_path):
    _round(tmp_path, "120000", "2026-12-01T10:00:00+08:00", None)
    assert arm(tmp_path) == []


def test_empty_lane_list_is_skipped(tmp_path):
    _round(tmp_path, "120000", "2026-12-01T10:00:00+08:00", [])
    assert arm(tmp_path) == []


def test_list_shaped_filing_is_skipped(tmp_path):
    _round(tmp_path, "120000", doc=[{"id": "p1", "filed_at": "2026-12-01T10:05:00+08:00"}])
    assert arm(tmp_path) == []


def test_filed_lanes_key_is_read_when_proposals_absent(tmp_path):
    _round(tmp_path, "120000", "2026-12-01T10:00:00+08:00", [_lane("p1", "2026-12-01T10:05:00+08:00")], key="filed_lanes")
    assert len(arm(tmp_path)) == 1


def test_mixed_offset_forms_compare_by_instant(tmp_path):
    _round(tmp_path, "120000", "2026-12-01T02:00:00+00:00", [_lane("p1", "2026-12-01T09:30:00+0800")])
    assert arm(tmp_path) == []
    _round(tmp_path, "130000", "2026-12-01T02:00:00+00:00", [_lane("p1", "2026-12-01T10:30:00+0800")])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "130000" in bad[0]


def test_two_rounds_only_the_offending_one_is_reported(tmp_path):
    _round(tmp_path, "120000", "2026-12-01T10:00:00+08:00", [_lane("p1", "2026-12-01T10:05:00+08:00")])
    _round(tmp_path, "130000", "2026-12-01T11:05:00+08:00", [_lane("p1", "2026-12-01T11:00:00+08:00")])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "120000" in bad[0]
    assert "130000" not in bad[0]


def test_gates_directory_absent_reports_nothing(tmp_path):
    assert arm(tmp_path) == []
