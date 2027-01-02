"""Tests for the raw-sample percentile-ordering arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _raw_sample_percentiles_are_ordered_unbound as arm,
)

_ORDERED = {
    "ttft_p50_ms": 12.0,
    "ttft_p99_ms": 18.0,
    "itl_p50_ms": 4.0,
    "itl_p99_ms": 9.0,
}


def _sample(**changes: object) -> dict:
    sample = dict(_ORDERED)
    sample.update(changes)
    return sample


def _write(
    root: Path,
    samples: object = None,
    name: str = "010101",
    case: str = "decode_b8",
    side: str = "baseline",
) -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "raw.json").write_text(
        json.dumps({side: {case: [_sample()] if samples is None else samples}}),
        encoding="utf-8",
    )


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_ordered_sample_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_an_equal_pair_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(ttft_p99_ms=12.0, itl_p99_ms=4.0)])
    assert arm(tmp_path) == []


def test_a_ttft_tail_below_its_median_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(ttft_p99_ms=9.0)])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010101" in rows[0]
    assert "baseline.decode_b8[0]" in rows[0]
    assert "ttft_p99_ms=9.0 below its own ttft_p50_ms=12.0" in rows[0]


def test_an_itl_tail_below_its_median_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(itl_p99_ms=1.5)])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "itl_p99_ms=1.5 below its own itl_p50_ms=4.0" in rows[0]


def test_both_fields_are_reported_separately(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(ttft_p99_ms=1.0, itl_p99_ms=0.5)])
    assert len(arm(tmp_path)) == 2


def test_each_sample_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(), _sample(ttft_p99_ms=11.0)])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "[1]" in rows[0]


def test_a_sample_without_the_tail_is_silent(tmp_path: Path) -> None:
    sample = _sample()
    del sample["ttft_p99_ms"]
    _write(tmp_path, [sample])
    assert arm(tmp_path) == []


def test_a_sample_without_the_median_is_silent(tmp_path: Path) -> None:
    sample = _sample()
    del sample["ttft_p50_ms"]
    _write(tmp_path, [sample])
    assert arm(tmp_path) == []


def test_a_tail_that_is_not_a_number_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(ttft_p99_ms="18")])
    assert arm(tmp_path) == []


def test_a_boolean_tail_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(itl_p99_ms=True)])
    assert arm(tmp_path) == []


def test_a_sample_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, ["nope"])
    assert arm(tmp_path) == []


def test_a_case_that_is_not_a_list_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"samples": []})
    assert arm(tmp_path) == []


def test_a_side_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "020202"
    folder.mkdir(parents=True)
    (folder / "raw.json").write_text(json.dumps({"baseline": [1]}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "030303"
    folder.mkdir(parents=True)
    (folder / "raw.json").write_text(json.dumps([1]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_record_that_is_not_json_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "040404"
    folder.mkdir(parents=True)
    (folder / "raw.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_raw_sample_percentiles_are_ordered_unbound(root)" in text
    assert "bad_raw_sample_percentiles_are_ordered" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "99th percentile is below its own median" in text
