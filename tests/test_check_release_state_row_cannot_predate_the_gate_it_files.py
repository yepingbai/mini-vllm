"""Tests for the row-cannot-predate-the-gate-it-files arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _row_cannot_predate_the_gate_it_files_unbound as arm,
)


def _write(
    root: Path,
    ran: object = "2026-12-21T19:42:00+0800",
    filed: object = "2026-12-21T19:43:00+0800",
    name: str = "010101",
    row: bool = True,
) -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "comparison.json").write_text(
        json.dumps({"created_at": ran}), encoding="utf-8"
    )
    if not row:
        return
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{name}.json").write_text(
        json.dumps({"created_at": filed}), encoding="utf-8"
    )


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_row_written_after_its_gate_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_row_written_at_the_same_second_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, filed="2026-12-21T19:42:00+0800")
    assert arm(tmp_path) == []


def test_a_row_written_before_its_gate_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, filed="2026-12-21T19:41:00+0800")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "ledger/010101.json" in rows[0]
    assert "before the gate it files finished at 2026-12-21T19:42:00+0800" in rows[0]


def test_a_row_a_day_early_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, filed="2026-12-20T19:43:00+0800")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "2026-12-20T19:43:00+0800" in rows[0]


def test_offsets_are_compared_on_the_same_clock(tmp_path: Path) -> None:
    # 11:44+0000 is 19:44+0800: later than 19:42+0800, so this row is fine.
    _write(tmp_path, filed="2026-12-21T11:44:00+0000")
    assert arm(tmp_path) == []


def test_an_earlier_instant_in_another_offset_is_reported(tmp_path: Path) -> None:
    # 11:00+0000 is 19:00+0800: earlier than 19:42+0800.
    _write(tmp_path, filed="2026-12-21T11:00:00+0000")
    assert len(arm(tmp_path)) == 1


def test_every_offending_gate_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, filed="2026-12-21T19:00:00+0800", name="020202")
    _write(tmp_path, filed="2026-12-21T18:00:00+0800", name="030303")
    assert len(arm(tmp_path)) == 2


def test_a_gate_without_a_row_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, filed="2026-12-21T19:00:00+0800", row=False)
    assert arm(tmp_path) == []


def test_a_gate_without_a_stamp_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, ran=None, filed="2026-12-21T19:00:00+0800")
    assert arm(tmp_path) == []


def test_a_row_without_a_stamp_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, filed=None)
    assert arm(tmp_path) == []


def test_a_stamp_without_an_offset_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, filed="2026-12-21T19:00:00")
    assert arm(tmp_path) == []


def test_a_stamp_that_is_not_text_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, filed=1734800000)
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "040404"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "040404.json").write_text(
        json.dumps({"created_at": "2026-12-21T19:00:00+0800"}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "050505"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps([1]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_row_cannot_predate_the_gate_it_files_unbound(root)" in text
    assert "bad_row_cannot_predate_the_gate_it_files" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a ledger row is stamped before the gate it files" in text
