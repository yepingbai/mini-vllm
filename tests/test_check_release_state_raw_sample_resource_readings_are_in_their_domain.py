"""Tests for the raw-sample resource-domain arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _raw_sample_resource_readings_are_in_their_domain_unbound as arm,
)

_READINGS = {"peak_rss_mb": 4300.5, "cpu_util": 0.62}


def _sample(**changes: object) -> dict:
    sample = dict(_READINGS)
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


def test_a_reading_inside_its_domain_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_share_of_exactly_one_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(cpu_util=1.0)])
    assert arm(tmp_path) == []


def test_a_share_just_above_zero_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(cpu_util=1e-9)])
    assert arm(tmp_path) == []


def test_zero_memory_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(peak_rss_mb=0.0)])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010101" in rows[0]
    assert "baseline.decode_b8[0] states peak_rss_mb=0.0" in rows[0]


def test_negative_memory_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(peak_rss_mb=-12.0)])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "states peak_rss_mb=-12.0" in rows[0]


def test_a_share_above_the_whole_machine_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(cpu_util=1.5)])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "states cpu_util=1.5 outside (0, 1]" in rows[0]


def test_a_share_of_zero_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(cpu_util=0.0)])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "states cpu_util=0.0 outside (0, 1]" in rows[0]


def test_a_negative_share_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(cpu_util=-0.2)])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "outside (0, 1]" in rows[0]


def test_both_figures_are_reported_separately(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(peak_rss_mb=0.0, cpu_util=2.0)])
    assert len(arm(tmp_path)) == 2


def test_each_sample_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(), _sample(cpu_util=0.0)])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "[1]" in rows[0]


def test_a_missing_peak_is_silent(tmp_path: Path) -> None:
    sample = _sample()
    del sample["peak_rss_mb"]
    _write(tmp_path, [sample])
    assert arm(tmp_path) == []


def test_a_missing_share_is_silent(tmp_path: Path) -> None:
    sample = _sample()
    del sample["cpu_util"]
    _write(tmp_path, [sample])
    assert arm(tmp_path) == []


def test_a_peak_that_is_not_a_number_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(peak_rss_mb="4300")])
    assert arm(tmp_path) == []


def test_a_boolean_share_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(cpu_util=True)])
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


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_raw_sample_resource_readings_are_in_their_domain_unbound(root)" in text
    assert "bad_raw_sample_resource_readings_are_in_their_domain" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "resource reading is outside its own domain" in text
