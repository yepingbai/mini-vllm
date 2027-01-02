"""Tests for the gate-cannot-finish-before-the-round-its-name-names arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_cannot_finish_before_the_round_its_name_names_unbound as arm,
)


def _write(root: Path, stamp: object = "2026-12-21T22:10:00+0800", name: str = "220059") -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "comparison.json").write_text(
        json.dumps({"created_at": stamp}), encoding="utf-8"
    )


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_gate_that_finished_after_its_start_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_gate_that_finished_at_its_start_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, stamp="2026-12-21T22:00:59+0800")
    assert arm(tmp_path) == []


def test_a_gate_that_finished_before_its_start_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, stamp="2026-12-21T21:50:00+0800")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/220059/comparison.json" in rows[0]
    assert "659 s before the round its directory names started" in rows[0]


def test_a_gate_that_finished_a_second_early_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, stamp="2026-12-21T22:00:58+0800")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "1 s before" in rows[0]


def test_a_stamp_in_another_offset_is_compared_on_its_own_clock(tmp_path: Path) -> None:
    # 14:10+0000 is 22:10+0800: after 22:00:59 local, so this is fine.
    _write(tmp_path, stamp="2026-12-21T14:10:00+0000")
    assert arm(tmp_path) == []


def test_a_midnight_rollover_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, stamp="2026-12-21T00:10:00+0800", name="235959")
    assert arm(tmp_path) == []


def test_every_offending_gate_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, stamp="2026-12-21T21:00:00+0800", name="220059")
    _write(tmp_path, stamp="2026-12-21T20:00:00+0800", name="210000")
    assert len(arm(tmp_path)) == 2


def test_a_directory_that_is_not_six_digits_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, stamp="2026-12-21T21:00:00+0800", name="220059-r4")
    assert arm(tmp_path) == []


def test_a_directory_of_letters_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, stamp="2026-12-21T21:00:00+0800", name="abcdef")
    assert arm(tmp_path) == []


def test_a_gate_without_a_stamp_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, stamp=None)
    assert arm(tmp_path) == []


def test_a_stamp_without_an_offset_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, stamp="2026-12-21T21:00:00")
    assert arm(tmp_path) == []


def test_a_stamp_that_is_not_text_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, stamp=1734800000)
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "220059"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "220059"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps([1]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_cannot_finish_before_the_round_its_name_names_unbound(root)" in text
    assert "bad_gate_cannot_finish_before_the_round_its_name_names" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate finished before the round its directory names started" in text
