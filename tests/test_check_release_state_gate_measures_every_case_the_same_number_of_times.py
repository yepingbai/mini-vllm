"""Tests for the every-case-same-population arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_measures_every_case_the_same_number_of_times_unbound as arm,
)

_CASES = ("decode_b1", "decode_b8", "prefill_512")


def _blocks(counts: dict) -> dict:
    return {
        case: {
            "baseline": {"samples": counts.get(case, 8)},
            "candidate": {"samples": counts.get(case, 8)},
        }
        for case in _CASES
    }


def _write(
    root: Path,
    counts: dict = None,
    name: str = "010101",
    metrics: object = None,
) -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    blocks = _blocks(counts or {}) if metrics is None else metrics
    (folder / "comparison.json").write_text(
        json.dumps({"metrics": blocks}), encoding="utf-8"
    )


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_uniform_populations_are_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_uniform_population_of_one_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {case: 1 for case in _CASES})
    assert arm(tmp_path) == []


def test_one_case_measured_less_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"prefill_512": 1})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/010101/comparison.json" in rows[0]
    assert "summarizes its cases over unequal populations" in rows[0]
    assert "prefill_512.baseline=1" in rows[0]
    assert "decode_b8.candidate=8" in rows[0]


def test_one_side_measured_less_is_reported(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "020202"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps(
            {
                "metrics": {
                    "decode_b1": {
                        "baseline": {"samples": 8},
                        "candidate": {"samples": 8},
                    },
                    "decode_b8": {
                        "baseline": {"samples": 8},
                        "candidate": {"samples": 7},
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "decode_b8.candidate=7" in rows[0]


def test_every_offending_gate_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"prefill_512": 2}, name="010101")
    _write(tmp_path, {"decode_b1": 3}, name="020202")
    assert len(arm(tmp_path)) == 2


def test_a_single_counted_case_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, metrics={"decode_b8": {"baseline": {"samples": 8}}})
    assert arm(tmp_path) == []


def test_a_gate_without_metrics_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "030303"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({"config": {}}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_metrics_block_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, metrics=["decode_b8"])
    assert arm(tmp_path) == []


def test_a_case_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, metrics={"decode_b8": 8, "decode_b1": {"baseline": {"samples": 1}}})
    assert arm(tmp_path) == []


def test_a_missing_count_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, metrics={"decode_b8": {"baseline": {}, "candidate": {"samples": 8}}})
    assert arm(tmp_path) == []


def test_a_count_that_is_text_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, metrics={"decode_b8": {"baseline": {"samples": "8"}}})
    assert arm(tmp_path) == []


def test_a_boolean_count_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, metrics={"decode_b8": {"baseline": {"samples": True}}})
    assert arm(tmp_path) == []


def test_a_side_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, metrics={"decode_b8": {"baseline": 8, "candidate": 8}})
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
    assert "_gate_measures_every_case_the_same_number_of_times_unbound(root)" in text
    assert "bad_gate_measures_every_case_the_same_number_of_times" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "summarizes its cases over unequal populations" in text
