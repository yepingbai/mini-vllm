"""Tests for the end-to-end-clears-its-first-token arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _raw_sample_end_to_end_clears_its_first_token_unbound as arm,
)

_SAMPLE = {"ttft_p50_ms": 12.5, "e2e_p50_ms": 340.0}


def _sample(**changes: object) -> dict:
    sample = dict(_SAMPLE)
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


def test_a_sample_that_finishes_after_its_first_token_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_single_token_sample_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(e2e_p50_ms=12.5)])
    assert arm(tmp_path) == []


def test_a_sample_one_microsecond_short_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(e2e_p50_ms=12.5 - 5e-10)])
    assert arm(tmp_path) == []


def test_a_sample_that_finishes_before_its_first_token_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(e2e_p50_ms=11.0)])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/010101/raw.json" in rows[0]
    assert "baseline.decode_b8[0]" in rows[0]
    assert "it finishes in 11.0 ms but its first token takes 12.5 ms" in rows[0]


def test_the_second_sample_is_reported_with_its_index(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(), _sample(e2e_p50_ms=1.0)])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "baseline.decode_b8[1]" in rows[0]


def test_every_offending_sample_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(e2e_p50_ms=1.0), _sample(e2e_p50_ms=2.0)])
    assert len(arm(tmp_path)) == 2


def test_every_side_and_case_is_read(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "020202"
    folder.mkdir(parents=True)
    (folder / "raw.json").write_text(
        json.dumps(
            {
                "baseline": {"decode_b1": [_sample(e2e_p50_ms=0.5)]},
                "candidate": {"prefill_512": [_sample(e2e_p50_ms=0.5)]},
            }
        ),
        encoding="utf-8",
    )
    rows = arm(tmp_path)
    assert len(rows) == 2
    assert any("baseline.decode_b1" in row for row in rows)
    assert any("candidate.prefill_512" in row for row in rows)


def test_a_missing_first_token_reading_is_silent(tmp_path: Path) -> None:
    sample = {"e2e_p50_ms": 340.0}
    _write(tmp_path, [sample])
    assert arm(tmp_path) == []


def test_a_missing_end_to_end_reading_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [{"ttft_p50_ms": 12.5}])
    assert arm(tmp_path) == []


def test_a_first_token_reading_that_is_not_a_number_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(ttft_p50_ms="12.5")])
    assert arm(tmp_path) == []


def test_an_end_to_end_reading_that_is_not_a_number_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(e2e_p50_ms=None)])
    assert arm(tmp_path) == []


def test_boolean_readings_are_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(ttft_p50_ms=True, e2e_p50_ms=False)])
    assert arm(tmp_path) == []


def test_a_sample_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, ["nope"])
    assert arm(tmp_path) == []


def test_a_case_that_is_not_a_list_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"samples": []})
    assert arm(tmp_path) == []


def test_a_side_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "030303"
    folder.mkdir(parents=True)
    (folder / "raw.json").write_text(json.dumps({"baseline": [1]}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "040404"
    folder.mkdir(parents=True)
    (folder / "raw.json").write_text(json.dumps([1]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_raw_sample_end_to_end_clears_its_first_token_unbound(root)" in text
    assert "bad_raw_sample_end_to_end_clears_its_first_token" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "finishes before its own first token" in text
