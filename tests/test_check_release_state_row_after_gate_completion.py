"""Tests for the row-after-gate-completion arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _row_after_gate_completion_unbound as arm  # noqa: E402


START = "2026-12-20T17:00:00+0800"
DURATION = 180.0


def _gate(root: Path, run: str, created_at=START, duration=DURATION) -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    document: dict = {"run_id": run}
    if created_at is not None:
        document["created_at"] = created_at
    if duration is not None:
        document["duration_s"] = duration
    (gate / "comparison.json").write_text(json.dumps(document), encoding="utf-8")


def _row(root: Path, run: str, created_at="2026-12-20T17:04:00+0800") -> None:
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    row: dict = {"run_id": run}
    if created_at is not None:
        row["created_at"] = created_at
    (ledger / f"{run}.json").write_text(json.dumps(row), encoding="utf-8")


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_no_row_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "175646")
    assert arm(tmp_path) == []


def test_a_row_written_after_the_gate_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "175646")
    _row(tmp_path, "175646")
    assert arm(tmp_path) == []


def test_a_row_written_exactly_at_the_end_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "175646")
    _row(tmp_path, "175646", created_at="2026-12-20T17:03:00+0800")
    assert arm(tmp_path) == []


def test_a_row_written_before_the_end_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "175646")
    _row(tmp_path, "175646", created_at="2026-12-20T17:01:00+0800")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/175646" in rows[0]
    assert START in rows[0] and "17:01:00" in rows[0]


def test_a_row_written_before_the_start_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "175646")
    _row(tmp_path, "175646", created_at="2026-12-20T16:59:00+0800")
    assert len(arm(tmp_path)) == 1


def test_a_gate_without_a_timestamp_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "175646", created_at=None)
    _row(tmp_path, "175646", created_at="2026-12-20T16:00:00+0800")
    assert arm(tmp_path) == []


def test_a_row_without_a_timestamp_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "175646")
    _row(tmp_path, "175646", created_at=None)
    assert arm(tmp_path) == []


def test_a_gate_without_a_duration_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "175646", duration=None)
    _row(tmp_path, "175646", created_at="2026-12-20T16:00:00+0800")
    assert arm(tmp_path) == []


def test_a_string_duration_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "175646", duration="180")
    _row(tmp_path, "175646", created_at="2026-12-20T16:00:00+0800")
    assert arm(tmp_path) == []


def test_a_boolean_duration_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "175646", duration=True)
    _row(tmp_path, "175646", created_at="2026-12-20T16:00:00+0800")
    assert arm(tmp_path) == []


def test_an_unparseable_timestamp_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "175646", created_at="last tuesday")
    _row(tmp_path, "175646")
    assert arm(tmp_path) == []


def test_a_naive_timestamp_is_read_as_naive(tmp_path: Path) -> None:
    _gate(tmp_path, "175646", created_at="2026-12-20T17:00:00")
    _row(tmp_path, "175646", created_at="2026-12-20T16:00:00")
    assert len(arm(tmp_path)) == 1


def test_mixed_zones_are_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "175646", created_at="2026-12-20T17:00:00+0800")
    _row(tmp_path, "175646", created_at="2026-12-20T09:00:00")
    assert arm(tmp_path) == []


def test_a_colon_offset_is_read(tmp_path: Path) -> None:
    _gate(tmp_path, "175646", created_at="2026-12-20T17:00:00+08:00")
    _row(tmp_path, "175646", created_at="2026-12-20T17:04:00+08:00")
    assert arm(tmp_path) == []


def test_one_bad_row_does_not_hide_another(tmp_path: Path) -> None:
    _gate(tmp_path, "175646")
    _row(tmp_path, "175646", created_at="2026-12-20T17:01:00+0800")
    _gate(tmp_path, "180000")
    _row(tmp_path, "180000")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "175646" in rows[0]
