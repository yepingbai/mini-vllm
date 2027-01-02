"""Tests for the gate-ttft-series-vs-ledger-row-series arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_ttft_values_are_the_rows_series_unbound as arm,
)

_SERIES = [12.0, 15.5, 11.25]


def _stat(values=None) -> dict:
    return {"ttft_values": list(_SERIES if values is None else values)}


def _write(
    root: Path,
    gate: object = None,
    row: object = None,
    name: str = "010101",
    case: str = "decode_b8",
    side: str = "baseline",
) -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    comparison = {"metrics": {case: {side: _stat() if gate is None else gate}}}
    (folder / "comparison.json").write_text(json.dumps(comparison), encoding="utf-8")
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    filed = {"metrics": {case: {side: _stat() if row is None else row}}}
    (ledger / f"{name}.json").write_text(json.dumps(filed), encoding="utf-8")


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_matching_series_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_reordered_series_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, row=_stat([15.5, 12.0, 11.25]))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010101" in rows[0]
    assert "decode_b8.baseline" in rows[0]
    assert "repetition 1 prints ttft 12.0 over the 15.5" in rows[0]


def test_a_drifting_value_is_reported_at_its_position(tmp_path: Path) -> None:
    _write(tmp_path, row=_stat([12.0, 15.5, 30.0]))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "repetition 3 prints ttft 11.25 over the 30.0" in rows[0]


def test_a_shorter_row_series_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, row=_stat([12.0, 15.5]))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "prints 3 ttft value(s) over the 2 its ledger row files" in rows[0]


def test_a_longer_row_series_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, row=_stat(_SERIES + [9.0]))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "prints 3 ttft value(s) over the 4 its ledger row files" in rows[0]


def test_a_gate_without_a_ledger_row_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "020202"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"metrics": {"decode_b8": {"baseline": _stat([99.0])}}}),
        encoding="utf-8",
    )
    assert arm(tmp_path) == []


def test_a_row_without_metrics_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    (tmp_path / "benchmarks" / "ledger" / "010101.json").write_text(
        json.dumps({"run_id": "010101"}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_case_the_row_does_not_hold_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    (tmp_path / "benchmarks" / "ledger" / "010101.json").write_text(
        json.dumps({"metrics": {"prefill_512": {"baseline": _stat()}}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_side_the_row_does_not_hold_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    (tmp_path / "benchmarks" / "ledger" / "010101.json").write_text(
        json.dumps({"metrics": {"decode_b8": {"candidate": _stat()}}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_missing_row_series_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, row={"ttft_values": None})
    assert arm(tmp_path) == []


def test_an_empty_row_series_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, row=_stat([]))
    assert arm(tmp_path) == []


def test_a_row_series_that_is_not_a_list_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, row=_stat("12,15"))
    assert arm(tmp_path) == []


def test_a_row_value_that_is_not_a_number_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, row=_stat([12.0, "15.5", 11.25]))
    assert arm(tmp_path) == []


def test_a_gate_series_that_is_not_a_list_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, gate={"ttft_values": 12.0})
    assert arm(tmp_path) == []


def test_a_gate_without_a_metrics_mapping_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "030303"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({"accuracy": {}}), encoding="utf-8")
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "030303.json").write_text(
        json.dumps({"metrics": {"decode_b8": {"baseline": _stat()}}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_each_case_and_side_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path)
    _write(tmp_path, row=_stat([12.0, 15.5, 99.0]), side="candidate")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "candidate" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_ttft_values_are_the_rows_series_unbound(root)" in text
    assert "bad_gate_ttft_values_are_the_rows_series" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "ttft series is not the series its ledger row files" in text
