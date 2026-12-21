"""Tests for the gate-duration-is-the-rows-duration arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_duration_is_the_rows_duration_unbound as arm,
)


def _write(
    root: Path,
    measured: object = 245.5,
    filed: object = 245.5,
    name: str = "010101",
    row: bool = True,
) -> None:
    gates = root / "benchmarks" / "results" / "gates" / name
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "comparison.json").write_text(
        json.dumps({"duration_s": measured}), encoding="utf-8"
    )
    if not row:
        return
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{name}.json").write_text(
        json.dumps({"gate_duration_s": filed}), encoding="utf-8"
    )


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_matching_durations_are_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_duration_that_differs_in_the_last_place_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, measured=245.5, filed=245.5000001)
    assert arm(tmp_path) == []


def test_a_different_duration_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, measured=245.5, filed=120.0)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/010101/comparison.json" in rows[0]
    assert "ran for 245.5 s but its ledger row files 120.0 s" in rows[0]


def test_a_zero_duration_row_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, filed=0)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "files 0.0 s" in rows[0]


def test_every_offending_gate_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, filed=1.0, name="010101")
    _write(tmp_path, filed=2.0, name="020202")
    assert len(arm(tmp_path)) == 2


def test_a_gate_without_a_ledger_row_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, filed=1.0, row=False)
    assert arm(tmp_path) == []


def test_a_gate_without_a_duration_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "030303"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({"config": {}}), encoding="utf-8")
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "030303.json").write_text(
        json.dumps({"gate_duration_s": 5.0}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_row_without_a_duration_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, filed=None)
    assert arm(tmp_path) == []


def test_a_gate_duration_that_is_text_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, measured="245.5")
    assert arm(tmp_path) == []


def test_a_row_duration_that_is_text_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, filed="245.5")
    assert arm(tmp_path) == []


def test_a_boolean_gate_duration_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, measured=True)
    assert arm(tmp_path) == []


def test_a_boolean_row_duration_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, filed=False)
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "040404"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps([1]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "050505"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_duration_is_the_rows_duration_unbound(root)" in text
    assert "bad_gate_duration_is_the_rows_duration" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "duration is not the duration its ledger row files" in text
