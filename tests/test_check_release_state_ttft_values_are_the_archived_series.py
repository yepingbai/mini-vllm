"""Tests for the gate-ttft-series-vs-archived-repetitions arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_ttft_values_are_the_archived_series_unbound as arm,
)

_SERIES = [12.0, 15.5, 11.25]


def _stat(**changes: object) -> dict:
    stat = {"ttft_values": list(_SERIES)}
    stat.update(changes)
    return stat


def _samples(values=None) -> list:
    return [{"ttft_p50_ms": value} for value in (_SERIES if values is None else values)]


def _write(
    root: Path,
    stat: object = None,
    samples: object = None,
    name: str = "010101",
    case: str = "decode_b8",
    side: str = "baseline",
) -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    comparison = {"metrics": {case: {side: _stat() if stat is None else stat}}}
    (folder / "comparison.json").write_text(json.dumps(comparison), encoding="utf-8")
    (folder / "raw.json").write_text(
        json.dumps({side: {case: _samples() if samples is None else samples}}),
        encoding="utf-8",
    )


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_matching_series_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_reordered_series_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _stat(ttft_values=[15.5, 12.0, 11.25]))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010101" in rows[0]
    assert "decode_b8" in rows[0]
    assert "repetition 1 prints ttft 15.5 over the archived 12.0" in rows[0]


def test_a_drifting_value_is_reported_at_its_position(tmp_path: Path) -> None:
    _write(tmp_path, _stat(ttft_values=[12.0, 15.5, 30.0]))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "repetition 3 prints ttft 30.0 over the archived 11.25" in rows[0]


def test_a_shorter_printed_series_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _stat(ttft_values=[12.0, 15.5]))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "prints 2 ttft value(s) over 3 archived repetition(s)" in rows[0]


def test_a_longer_printed_series_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _stat(ttft_values=_SERIES + [9.0]))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "prints 4 ttft value(s) over 3 archived repetition(s)" in rows[0]


def test_a_gate_without_a_raw_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "020202"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"metrics": {"decode_b8": {"baseline": _stat(ttft_values=[99.0])}}}),
        encoding="utf-8",
    )
    assert arm(tmp_path) == []


def test_a_side_the_raw_record_does_not_hold_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "030303"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"metrics": {"decode_b8": {"candidate": _stat()}}}), encoding="utf-8"
    )
    (folder / "raw.json").write_text(
        json.dumps({"baseline": {"decode_b8": _samples()}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_case_the_raw_record_does_not_hold_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, samples=[])
    assert arm(tmp_path) == []


def test_a_sample_without_a_time_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, samples=[{"ttft_p50_ms": 12.0}, {}])
    assert arm(tmp_path) == []


def test_a_sample_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, samples=["nope"])
    assert arm(tmp_path) == []


def test_a_time_that_is_not_a_number_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, samples=[{"ttft_p50_ms": "12"}])
    assert arm(tmp_path) == []


def test_a_boolean_time_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, samples=[{"ttft_p50_ms": True}])
    assert arm(tmp_path) == []


def test_a_missing_printed_series_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _stat(ttft_values=None))
    assert arm(tmp_path) == []


def test_an_empty_printed_series_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _stat(ttft_values=[]))
    assert arm(tmp_path) == []


def test_a_printed_series_that_is_not_a_list_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _stat(ttft_values="12,15"))
    assert arm(tmp_path) == []


def test_a_printed_value_that_is_not_a_number_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _stat(ttft_values=[12.0, "15.5", 11.25]))
    assert arm(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "040404"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps([1]), encoding="utf-8")
    (folder / "raw.json").write_text(
        json.dumps({"baseline": {"decode_b8": _samples()}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_raw_record_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "050505"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"metrics": {"decode_b8": {"baseline": _stat()}}}), encoding="utf-8"
    )
    (folder / "raw.json").write_text(json.dumps([1]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_case_and_side_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path)
    _write(tmp_path, _stat(ttft_values=[12.0, 15.5, 99.0]), side="candidate")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "candidate" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_ttft_values_are_the_archived_series_unbound(root)" in text
    assert "bad_gate_ttft_values_are_the_archived_series" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "ttft series is not the series it archived" in text
