"""Tests for the gate-load-average-is-a-reading-the-machine-can-have arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_load_average_is_a_reading_the_machine_can_have_unbound as arm,
)


def _write(root: Path, reading: object = None, name: str = "010101", present: bool = True) -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    doc: dict = {"config": {}}
    if present:
        doc["loadavg"] = [0.5, 0.4, 0.3] if reading is None else reading
    (folder / "comparison.json").write_text(json.dumps(doc), encoding="utf-8")


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_three_window_reading_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_reading_with_zero_load_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, reading=[0, 0, 0])
    assert arm(tmp_path) == []


def test_a_negative_window_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, reading=[0.5, -0.1, 0.3])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/010101/comparison.json" in rows[0]
    assert "holds -0.1, which is below zero" in rows[0]


def test_two_windows_are_reported(tmp_path: Path) -> None:
    _write(tmp_path, reading=[0.5, 0.4])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "holds 2 window(s) instead of three" in rows[0]


def test_four_windows_are_reported(tmp_path: Path) -> None:
    _write(tmp_path, reading=[0.5, 0.4, 0.3, 0.2])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "holds 4 window(s) instead of three" in rows[0]


def test_a_text_window_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, reading=[0.5, "0.4", 0.3])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "not a number" in rows[0]


def test_a_null_window_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, reading=[0.5, None, 0.3])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "not a number" in rows[0]


def test_a_boolean_window_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, reading=[0.5, True, 0.3])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "not a number" in rows[0]


def test_every_offending_gate_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, reading=[-1, 0, 0], name="020202")
    _write(tmp_path, reading=[0, 0], name="030303")
    assert len(arm(tmp_path)) == 2


def test_a_gate_without_a_reading_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, present=False)
    assert arm(tmp_path) == []


def test_a_reading_that_is_not_a_list_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, reading="0.5 0.4 0.3")
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "040404"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "050505"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps([1]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_load_average_is_a_reading_the_machine_can_have_unbound(root)" in text
    assert "bad_gate_load_average_is_a_reading_the_machine_can_have" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a load average the machine cannot have reported" in text
