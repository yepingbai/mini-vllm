"""Tests for the both-sides-same-population arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_case_measures_both_sides_the_same_number_of_times_unbound as arm,
)


def _write(
    root: Path,
    baseline: object = 4,
    candidate: object = 4,
    name: str = "010101",
    case: str = "decode_b8",
) -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "comparison.json").write_text(
        json.dumps(
            {
                "metrics": {
                    case: {
                        "baseline": {"samples": baseline},
                        "candidate": {"samples": candidate},
                    }
                }
            }
        ),
        encoding="utf-8",
    )


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_matching_populations_are_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_single_repetition_on_each_side_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, baseline=1, candidate=1)
    assert arm(tmp_path) == []


def test_a_short_candidate_population_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, baseline=4, candidate=3)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/010101/comparison.json" in rows[0]
    assert "decode_b8" in rows[0]
    assert "summarizes 4 baseline repetition(s) but 3 candidate repetition(s)" in rows[0]


def test_a_long_candidate_population_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, baseline=2, candidate=5)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "summarizes 2 baseline repetition(s) but 5 candidate repetition(s)" in rows[0]


def test_a_zero_count_on_one_side_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, baseline=0, candidate=4)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "summarizes 0 baseline" in rows[0]


def test_every_case_is_read(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "020202"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps(
            {
                "metrics": {
                    "decode_b1": {
                        "baseline": {"samples": 4},
                        "candidate": {"samples": 2},
                    },
                    "decode_b8": {
                        "baseline": {"samples": 4},
                        "candidate": {"samples": 4},
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "decode_b1" in rows[0]


def test_every_offending_gate_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, candidate=1, name="010101")
    _write(tmp_path, baseline=1, candidate=9, name="020202")
    assert len(arm(tmp_path)) == 2


def test_a_missing_metrics_block_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "030303"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({"config": {}}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_metrics_block_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "040404"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"metrics": ["decode_b8"]}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_case_without_a_candidate_side_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "050505"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"metrics": {"decode_b8": {"baseline": {"samples": 4}}}}),
        encoding="utf-8",
    )
    assert arm(tmp_path) == []


def test_a_case_without_a_baseline_side_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "060606"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"metrics": {"decode_b8": {"candidate": {"samples": 4}}}}),
        encoding="utf-8",
    )
    assert arm(tmp_path) == []


def test_a_missing_count_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "070707"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps(
            {
                "metrics": {
                    "decode_b8": {
                        "baseline": {"samples": 4},
                        "candidate": {},
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    assert arm(tmp_path) == []


def test_a_count_that_is_text_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, baseline="4", candidate=4)
    assert arm(tmp_path) == []


def test_a_boolean_count_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, baseline=True, candidate=4)
    assert arm(tmp_path) == []


def test_a_side_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "080808"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"metrics": {"decode_b8": {"baseline": 4, "candidate": 4}}}),
        encoding="utf-8",
    )
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "090909"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps([1]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "101010"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_case_measures_both_sides_the_same_number_of_times_unbound(root)" in text
    assert "bad_gate_case_measures_both_sides_the_same_number_of_times" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "summarizes its two sides over different populations" in text
