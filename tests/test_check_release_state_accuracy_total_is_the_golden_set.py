"""Tests for the accuracy-total arm: a block totals the twelve golden cases."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._an_accuracy_block_totals_the_golden_set_unbound


def write_row(root: Path, run_id: str, accuracy: object) -> None:
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run_id}.json").write_text(
        json.dumps({"run_id": run_id, "accuracy": accuracy}), encoding="utf-8"
    )


def test_a_row_scored_over_twelve_cases_is_silent(tmp_path: Path) -> None:
    write_row(tmp_path, "064322", {"total": 12})
    assert arm(tmp_path) == []


def test_a_wider_total_is_reported(tmp_path: Path) -> None:
    write_row(tmp_path, "064322", {"total": 13})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "064322" in bad[0]
    assert "13" in bad[0]


def test_a_narrower_total_is_reported(tmp_path: Path) -> None:
    write_row(tmp_path, "064322", {"total": 11})
    assert len(arm(tmp_path)) == 1


def test_a_null_accuracy_block_is_skipped(tmp_path: Path) -> None:
    write_row(tmp_path, "064322", None)
    assert arm(tmp_path) == []


def test_an_absent_total_is_skipped(tmp_path: Path) -> None:
    write_row(tmp_path, "064322", {"exact": 12})
    assert arm(tmp_path) == []


def test_a_null_total_is_skipped(tmp_path: Path) -> None:
    write_row(tmp_path, "064322", {"total": None})
    assert arm(tmp_path) == []


def test_a_string_total_is_skipped(tmp_path: Path) -> None:
    write_row(tmp_path, "064322", {"total": "12"})
    assert arm(tmp_path) == []


def test_a_boolean_total_is_skipped(tmp_path: Path) -> None:
    write_row(tmp_path, "064322", {"total": True})
    assert arm(tmp_path) == []


def test_an_accuracy_block_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    write_row(tmp_path, "064322", [12])
    assert arm(tmp_path) == []


def test_a_missing_ledger_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_row_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "064322.json").write_text("[1, 2]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unparseable_row_is_skipped(tmp_path: Path) -> None:
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "064322.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_file_that_is_not_a_six_digit_run_is_ignored(tmp_path: Path) -> None:
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "notes.json").write_text(json.dumps({"accuracy": {"total": 99}}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_every_bad_row_is_reported(tmp_path: Path) -> None:
    write_row(tmp_path, "064322", {"total": 13})
    write_row(tmp_path, "064323", {"total": 11})
    assert len(arm(tmp_path)) == 2


def test_the_message_names_the_file_it_read(tmp_path: Path) -> None:
    write_row(tmp_path, "064322", {"total": 5})
    bad = arm(tmp_path)
    assert "benchmarks/ledger/064322.json" in bad[0]


def test_the_message_says_the_denominator_is_not_the_set(tmp_path: Path) -> None:
    write_row(tmp_path, "064322", {"total": 5})
    assert "twelve golden cases" in arm(tmp_path)[0]


def test_a_good_row_beside_a_bad_one_stays_silent(tmp_path: Path) -> None:
    write_row(tmp_path, "064322", {"total": 12})
    write_row(tmp_path, "064323", {"total": 9})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "064323" in bad[0]
    assert "064322" not in bad[0]


def test_an_integer_total_of_twelve_is_the_only_silent_count(tmp_path: Path) -> None:
    write_row(tmp_path, "064322", {"total": 12, "exact": 9, "passed": True})
    assert arm(tmp_path) == []
