"""Tests for the lane-count arm: a decision counts the proposals its filing holds."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = getattr(crs, "_a_lane_count_counts_the_proposals_the_filing_holds" + "_unbound")


def write_round(root: Path, run_id: str, count: object, entries: object) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    if count is not None:
        (gates / "proposals_decision.json").write_text(
            json.dumps({"lane_count": count}), encoding="utf-8"
        )
    if entries is not None:
        (gates / "proposals.json").write_text(json.dumps({"proposals": entries}), encoding="utf-8")


def three() -> list[dict]:
    return [{"id": "p1"}, {"id": "p2"}, {"id": "p3"}]


def test_the_matching_count_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "154006", 3, three())
    assert arm(tmp_path) == []


def test_a_count_one_too_high_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "154006", 4, three())
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "154006" in bad[0]


def test_a_count_one_too_low_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "154006", 2, three())
    assert len(arm(tmp_path)) == 1


def test_the_message_quotes_both_numbers(tmp_path: Path) -> None:
    write_round(tmp_path, "154006", 7, three())
    message = arm(tmp_path)[0]
    assert "7" in message
    assert "3" in message


def test_the_message_quotes_both_paths(tmp_path: Path) -> None:
    write_round(tmp_path, "154006", 7, three())
    message = arm(tmp_path)[0]
    assert "proposals_decision.json" in message
    assert "proposals.json" in message


def test_an_empty_filing_with_a_zero_count_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "154006", 0, [])
    assert arm(tmp_path) == []


def test_an_empty_filing_with_a_positive_count_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "154006", 2, [])
    assert len(arm(tmp_path)) == 1


def test_a_round_without_a_decision_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "154006", None, three())
    assert arm(tmp_path) == []


def test_a_round_without_a_filing_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "154006", 3, None)
    assert arm(tmp_path) == []


def test_a_missing_lane_count_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "154006"
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "proposals_decision.json").write_text(json.dumps({"approved": {}}), encoding="utf-8")
    (gates / "proposals.json").write_text(json.dumps({"proposals": three()}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_boolean_lane_count_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "154006", True, three())
    assert arm(tmp_path) == []


def test_a_string_lane_count_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "154006", "3", three())
    assert arm(tmp_path) == []


def test_a_float_lane_count_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "154006", 3.0, three())
    assert arm(tmp_path) == []


def test_a_filing_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "154006"
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "proposals_decision.json").write_text(json.dumps({"lane_count": 3}), encoding="utf-8")
    (gates / "proposals.json").write_text(json.dumps([{"id": "p1"}]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_proposals_field_that_is_not_a_list_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "154006", 3, {"p1": 1})
    assert arm(tmp_path) == []


def test_entries_that_are_not_objects_are_not_counted(tmp_path: Path) -> None:
    write_round(tmp_path, "154006", 2, [{"id": "p1"}, {"id": "p2"}, "junk"])
    assert arm(tmp_path) == []


def test_the_grandfathered_round_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "052240", 3, [{"id": f"p{i}"} for i in range(8)])
    assert arm(tmp_path) == []


def test_the_same_break_in_another_round_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "052240", 3, [{"id": f"p{i}"} for i in range(8)])
    write_round(tmp_path, "154006", 3, [{"id": f"p{i}"} for i in range(8)])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "154006" in bad[0]


def test_every_round_is_reported_in_order(tmp_path: Path) -> None:
    write_round(tmp_path, "120000", 5, three())
    write_round(tmp_path, "090000", 9, three())
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert "090000" in bad[0]
    assert "120000" in bad[1]
