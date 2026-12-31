"""Tests for the record-stamp arm: a row is not dated before its id clock."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._a_record_is_stamped_after_the_clock_it_is_named_for_unbound


def write_row(root: Path, run_id: str, created_at: object) -> None:
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    doc: dict = {"cycle": run_id}
    if created_at is not None:
        doc["created_at"] = created_at
    (ledger / f"{run_id}.json").write_text(json.dumps(doc), encoding="utf-8")


def test_a_row_stamped_after_its_clock_is_silent(tmp_path: Path) -> None:
    write_row(tmp_path, "124410", "2025-11-20T12:50:11+0800")
    assert arm(tmp_path) == []


def test_a_row_stamped_on_its_own_clock_is_silent(tmp_path: Path) -> None:
    write_row(tmp_path, "124410", "2025-11-20T12:44:10+0800")
    assert arm(tmp_path) == []


def test_a_row_stamped_a_second_before_its_clock_is_reported(tmp_path: Path) -> None:
    write_row(tmp_path, "124410", "2025-11-20T12:44:09+0800")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "124410" in bad[0]
    assert "12:44:10" in bad[0]


def test_a_row_stamped_an_hour_before_its_clock_is_reported(tmp_path: Path) -> None:
    write_row(tmp_path, "160300", "2025-11-20T15:37:10+0800")
    assert len(arm(tmp_path)) == 1


def test_a_row_stamped_hours_later_the_same_day_is_silent(tmp_path: Path) -> None:
    write_row(tmp_path, "100000", "2025-11-20T23:59:59+0800")
    assert arm(tmp_path) == []


def test_a_row_is_read_against_the_evening_clock_of_the_day_it_can_name(tmp_path: Path) -> None:
    write_row(tmp_path, "230000", "2025-11-21T00:02:11+0800")
    assert arm(tmp_path) == []
    write_row(tmp_path, "140000", "2025-11-20T13:59:00+0800")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "140000" in bad[0]


def test_a_rerun_suffix_keeps_the_parent_clock(tmp_path: Path) -> None:
    write_row(tmp_path, "135500-r5", "2025-11-20T13:49:40+0800")
    assert len(arm(tmp_path)) == 1


def test_a_rerun_suffix_after_the_parent_clock_is_silent(tmp_path: Path) -> None:
    write_row(tmp_path, "135500-r5", "2025-11-20T14:02:00+0800")
    assert arm(tmp_path) == []


def test_a_row_without_a_stamp_is_skipped(tmp_path: Path) -> None:
    write_row(tmp_path, "124410", None)
    assert arm(tmp_path) == []


def test_a_stamp_that_is_not_a_string_is_skipped(tmp_path: Path) -> None:
    write_row(tmp_path, "124410", 20251120)
    assert arm(tmp_path) == []


def test_a_stamp_that_does_not_parse_is_skipped(tmp_path: Path) -> None:
    write_row(tmp_path, "124410", "yesterday")
    assert arm(tmp_path) == []


def test_a_stamp_with_a_bad_offset_is_skipped(tmp_path: Path) -> None:
    write_row(tmp_path, "124410", "2025-11-20T12:50:11+9999")
    assert arm(tmp_path) == []


def test_an_id_without_a_clock_is_skipped(tmp_path: Path) -> None:
    write_row(tmp_path, "lin-150004", "2025-11-20T09:00:00+0800")
    assert arm(tmp_path) == []


def test_an_id_shorter_than_six_digits_is_skipped(tmp_path: Path) -> None:
    write_row(tmp_path, "12441", "2025-11-20T09:00:00+0800")
    assert arm(tmp_path) == []


def test_a_row_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "124410.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_row_that_does_not_parse_is_skipped(tmp_path: Path) -> None:
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "124410.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_ledger_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_one_bad_row_does_not_hide_the_next(tmp_path: Path) -> None:
    write_row(tmp_path, "124410", "2025-11-20T12:44:09+0800")
    write_row(tmp_path, "160300", "2025-11-20T15:37:10+0800")
    write_row(tmp_path, "170000", "2025-11-20T17:00:01+0800")
    assert len(arm(tmp_path)) == 2
