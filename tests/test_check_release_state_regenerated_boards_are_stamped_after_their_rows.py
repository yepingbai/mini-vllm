"""Tests for the regenerated-board stamp arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _regenerated_boards_are_stamped_after_the_rows_they_summarize_unbound as arm,
)


def _write(root: Path, row_stamp: str, board_stamp: str, board="dashboard/dashboard.json") -> None:
    led = root / "benchmarks" / "ledger"
    led.mkdir(parents=True, exist_ok=True)
    (led / "030308.json").write_text(
        json.dumps({"run_id": "030308", "created_at": row_stamp}), encoding="utf-8")
    path = root / "benchmarks" / "results" / board
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"generated_at": board_stamp}), encoding="utf-8")


def test_no_ledger_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_board_stamped_after_its_row_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "2026-12-21T03:09:29+0800", "2026-12-21T03:09:36+0800")
    assert arm(tmp_path) == []


def test_a_board_stamped_at_the_same_second_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "2026-12-21T03:09:29+0800", "2026-12-21T03:09:29+0800")
    assert arm(tmp_path) == []


def test_a_board_stamped_before_its_row_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "2026-12-21T03:09:29+0800", "2026-12-21T03:00:00+0800")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "before the newest ledger row" in rows[0]


def test_the_ledger_index_is_checked_too(tmp_path: Path) -> None:
    _write(tmp_path, "2026-12-21T03:09:29+0800", "2026-12-21T03:00:00+0800",
           board="dashboard/ledger-index.json")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "ledger-index.json" in rows[0]


def test_the_gate_registry_is_checked_too(tmp_path: Path) -> None:
    _write(tmp_path, "2026-12-21T03:09:29+0800", "2026-12-21T03:00:00+0800",
           board="gate_registry.json")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gate_registry.json" in rows[0]


def test_a_newest_row_behind_an_older_one_is_not_the_reference(tmp_path: Path) -> None:
    led = tmp_path / "benchmarks" / "ledger"
    led.mkdir(parents=True, exist_ok=True)
    (led / "010000.json").write_text(
        json.dumps({"created_at": "2026-12-21T01:00:00+0800"}), encoding="utf-8")
    (led / "030308.json").write_text(
        json.dumps({"created_at": "2026-12-21T03:09:29+0800"}), encoding="utf-8")
    path = tmp_path / "benchmarks" / "results" / "dashboard" / "dashboard.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"generated_at": "2026-12-21T02:00:00+0800"}),
                    encoding="utf-8")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "03:09:29" in rows[0]


def test_a_naive_row_stamp_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, "2026-12-21T03:09:29", "2026-12-21T03:00:00+0800")
    assert arm(tmp_path) == []


def test_a_row_without_a_stamp_is_out_of_scope(tmp_path: Path) -> None:
    led = tmp_path / "benchmarks" / "ledger"
    led.mkdir(parents=True, exist_ok=True)
    (led / "030308.json").write_text(json.dumps({"run_id": "030308"}), encoding="utf-8")
    path = tmp_path / "benchmarks" / "results" / "dashboard" / "dashboard.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"generated_at": "2026-12-21T03:00:00+0800"}),
                    encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_board_without_a_stamp_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, "2026-12-21T03:09:29+0800", None)
    assert arm(tmp_path) == []


def test_a_missing_board_is_out_of_scope(tmp_path: Path) -> None:
    led = tmp_path / "benchmarks" / "ledger"
    led.mkdir(parents=True, exist_ok=True)
    (led / "030308.json").write_text(
        json.dumps({"created_at": "2026-12-21T03:09:29+0800"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_row_is_out_of_scope(tmp_path: Path) -> None:
    led = tmp_path / "benchmarks" / "ledger"
    led.mkdir(parents=True, exist_ok=True)
    (led / "030308.json").write_text("{", encoding="utf-8")
    path = tmp_path / "benchmarks" / "results" / "dashboard" / "dashboard.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"generated_at": "2026-12-21T03:00:00+0800"}),
                    encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_board_is_out_of_scope(tmp_path: Path) -> None:
    led = tmp_path / "benchmarks" / "ledger"
    led.mkdir(parents=True, exist_ok=True)
    (led / "030308.json").write_text(
        json.dumps({"created_at": "2026-12-21T03:09:29+0800"}), encoding="utf-8")
    path = tmp_path / "benchmarks" / "results" / "dashboard" / "dashboard.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_board_in_another_offset_is_ordered_correctly(tmp_path: Path) -> None:
    _write(tmp_path, "2026-12-21T03:09:29+0800", "2026-12-20T19:10:00+0000")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_regenerated_boards_are_stamped_after_the_rows_they_summarize_unbound(root)" in text
    assert "bad_regenerated_boards_are_stamped_after_the_rows_they_summarize" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a regenerated board is stamped before the ledger row it summarizes" in text
