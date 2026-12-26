"""Tests for the published sample-throughput arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_out_tok_s_is_the_middle_of_the_archived_samples_unbound as arm,
)

_VALUES = [10.0, 20.0, 30.0]


def _stat(**changes: object) -> dict:
    stat = {"out_tok_s": 20.0, "samples": 3}
    stat.update(changes)
    return stat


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
    if samples is None:
        samples = [{"out_tok_s": value} for value in _VALUES]
    (folder / "raw.json").write_text(
        json.dumps({side: {case: samples}}), encoding="utf-8"
    )


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_matching_pair_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_an_even_count_takes_the_mean_of_the_middle(tmp_path: Path) -> None:
    samples = [{"out_tok_s": value} for value in (10.0, 20.0, 30.0, 40.0)]
    _write(tmp_path, _stat(out_tok_s=25.0, samples=4), samples)
    assert arm(tmp_path) == []


def test_a_median_that_is_not_the_middle_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _stat(out_tok_s=34.6))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010101" in rows[0]
    assert "decode_b8" in rows[0]
    assert "middle is 20.0" in rows[0]


def test_a_sample_count_that_is_not_the_list_length_is_reported(
    tmp_path: Path,
) -> None:
    _write(tmp_path, _stat(samples=8))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "samples=8" in rows[0]
    assert "3 archived" in rows[0]


def test_both_failures_are_reported_separately(tmp_path: Path) -> None:
    _write(tmp_path, _stat(out_tok_s=1.0, samples=9))
    rows = arm(tmp_path)
    assert len(rows) == 2


def test_a_gate_without_a_raw_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "010101"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"metrics": {"decode_b8": {"baseline": _stat(out_tok_s=99.0)}}}),
        encoding="utf-8",
    )
    assert arm(tmp_path) == []


def test_a_case_the_raw_record_does_not_hold_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, samples=[])
    assert arm(tmp_path) == []


def test_a_side_the_raw_record_does_not_hold_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "010101"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"metrics": {"decode_b8": {"candidate": _stat(out_tok_s=99.0)}}}),
        encoding="utf-8",
    )
    (folder / "raw.json").write_text(
        json.dumps({"baseline": {"decode_b8": [{"out_tok_s": 10.0}]}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_sample_without_a_rate_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, samples=[{"out_tok_s": 10.0}, {}])
    assert arm(tmp_path) == []


def test_a_sample_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, samples=["nope"])
    assert arm(tmp_path) == []


def test_a_rate_that_is_not_a_number_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, samples=[{"out_tok_s": "10"}])
    assert arm(tmp_path) == []


def test_a_boolean_rate_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, samples=[{"out_tok_s": True}])
    assert arm(tmp_path) == []


def test_a_missing_published_rate_is_silent(tmp_path: Path) -> None:
    stat = _stat(samples=3)
    del stat["out_tok_s"]
    _write(tmp_path, stat)
    assert arm(tmp_path) == []


def test_a_missing_sample_count_is_silent(tmp_path: Path) -> None:
    stat = _stat()
    del stat["samples"]
    _write(tmp_path, stat)
    assert arm(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "010101"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps([1]), encoding="utf-8")
    (folder / "raw.json").write_text(json.dumps({"baseline": {}}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_case_and_side_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path)
    _write(tmp_path, _stat(out_tok_s=99.0), side="candidate")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "candidate" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_out_tok_s_is_the_middle_of_the_archived_samples_unbound(root)" in text
    assert "bad_gate_out_tok_s_is_the_middle_of_the_archived_samples" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "published sample throughput is not the middle" in text
