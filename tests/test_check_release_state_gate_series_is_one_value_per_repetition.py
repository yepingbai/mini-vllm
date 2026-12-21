"""Tests for the gate-series-is-one-value-per-repetition arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_series_is_one_value_per_repetition_unbound as arm,
)


def _write(root: Path, side: object, name: str = "220059") -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "comparison.json").write_text(
        json.dumps({"metrics": {"decode_b8": {"baseline": side}}}), encoding="utf-8"
    )


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_series_as_long_as_the_count_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"samples": 3, "ttft_values": [1.0, 2.0, 3.0]})
    assert arm(tmp_path) == []


def test_a_short_series_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"samples": 4, "ttft_values": [1.0, 2.0, 3.0]})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "4" in bad[0] and "3" in bad[0]


def test_a_padded_series_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"samples": 2, "ttft_values": [1.0, 2.0, 3.0]})
    assert len(arm(tmp_path)) == 1


def test_the_message_names_the_case_and_side(tmp_path: Path) -> None:
    _write(tmp_path, {"samples": 5, "ttft_values": []})
    assert "decode_b8.baseline" in arm(tmp_path)[0]


def test_a_side_without_a_count_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"ttft_values": [1.0, 2.0]})
    assert arm(tmp_path) == []


def test_a_zero_count_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"samples": 0, "ttft_values": [1.0]})
    assert arm(tmp_path) == []


def test_a_negative_count_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"samples": -1, "ttft_values": [1.0]})
    assert arm(tmp_path) == []


def test_a_boolean_count_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"samples": True, "ttft_values": [1.0]})
    assert arm(tmp_path) == []


def test_a_count_that_is_not_a_number_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"samples": "3", "ttft_values": [1.0]})
    assert arm(tmp_path) == []


def test_a_missing_series_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"samples": 4})
    assert arm(tmp_path) == []


def test_a_series_that_is_not_a_list_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"samples": 4, "ttft_values": 4.0})
    assert arm(tmp_path) == []


def test_a_record_without_metrics_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "220059"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({"run_id": "220059"}), encoding="utf-8")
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
    assert "_gate_series_is_one_value_per_repetition_unbound(root)" in text
    assert "bad_gate_series_is_one_value_per_repetition" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate prints a first-token series of a different length" in text
