"""Tests for the day arm: a decision is stamped on the day its filing was written."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._a_decision_is_stamped_on_the_day_its_filing_was_written_unbound

FILED = "2026-12-29T15:10:36+08:00"


def write_round(root: Path, run_id: str, filed: object, decided: object) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    if filed is not None:
        (gates / "proposals.json").write_text(json.dumps({"filed_at": filed}), encoding="utf-8")
    if decided is not None:
        (gates / "proposals_decision.json").write_text(
            json.dumps({"decided_at": decided}), encoding="utf-8"
        )


def test_the_same_day_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "151036", FILED, "2026-12-29T15:20:00+08:00")
    assert arm(tmp_path) == []


def test_the_same_stamp_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "151036", FILED, FILED)
    assert arm(tmp_path) == []


def test_the_next_day_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "151036", FILED, "2026-12-30T09:00:00+08:00")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "151036" in bad[0]


def test_the_message_quotes_both_days(tmp_path: Path) -> None:
    write_round(tmp_path, "151036", FILED, "2026-12-28T23:59:59+08:00")
    message = arm(tmp_path)[0]
    assert "2026-12-28" in message
    assert "2026-12-29" in message


def test_a_round_without_a_filing_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "151036", None, FILED)
    assert arm(tmp_path) == []


def test_a_round_without_a_decision_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "151036", FILED, None)
    assert arm(tmp_path) == []


def test_a_filing_without_a_stamp_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "151036", None, FILED)
    (tmp_path / "benchmarks/results/gates/151036/proposals.json").write_text(
        json.dumps({"proposals": []}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_decision_without_a_stamp_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "151036", FILED, None)
    (tmp_path / "benchmarks/results/gates/151036/proposals_decision.json").write_text(
        json.dumps({"filed": []}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_an_unreadable_filing_stamp_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "151036", "<later>", FILED)
    assert arm(tmp_path) == []


def test_an_unreadable_decision_stamp_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "151036", FILED, "<later>")
    assert arm(tmp_path) == []


def test_an_empty_stamp_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "151036", "", FILED)
    assert arm(tmp_path) == []


def test_a_filing_that_does_not_parse_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "151036"
    gates.mkdir(parents=True)
    (gates / "proposals.json").write_text("{", encoding="utf-8")
    (gates / "proposals_decision.json").write_text(json.dumps({"decided_at": FILED}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_decision_that_does_not_parse_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "151036"
    gates.mkdir(parents=True)
    (gates / "proposals.json").write_text(json.dumps({"filed_at": FILED}), encoding="utf-8")
    (gates / "proposals_decision.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_different_time_zone_on_the_same_day_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "151036", FILED, "2026-12-29T00:30:00+00:00")
    assert arm(tmp_path) == []


def test_a_naive_stamp_on_the_same_day_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "151036", "2026-12-29T15:10:36", "2026-12-29T16:00:00")
    assert arm(tmp_path) == []


def test_one_bad_round_does_not_hide_the_next(tmp_path: Path) -> None:
    write_round(tmp_path, "151036", FILED, "2026-12-30T09:00:00+08:00")
    write_round(tmp_path, "151037", FILED, FILED)
    write_round(tmp_path, "151038", FILED, "2026-12-27T09:00:00+08:00")
    assert len(arm(tmp_path)) == 2


def test_midnight_one_second_apart_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "151036", "2026-12-29T23:59:59+08:00", "2026-12-30T00:00:00+08:00")
    assert len(arm(tmp_path)) == 1
