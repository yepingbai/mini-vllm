"""Tests for the headline-throughput arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_primary_tok_s_is_the_middle_of_its_own_series_unbound as arm,
)

#: 10, 20, 30: median 20, population CV sqrt(200/3)/20.
_VALUES = [10.0, 20.0, 30.0]
_CV = ((((10.0 - 20.0) ** 2) + 0.0 + ((30.0 - 20.0) ** 2)) / 3.0) ** 0.5 / 20.0


def _stat(**changes: object) -> dict:
    stat = {
        "primary_tok_s": 20.0,
        "primary_tok_s_values": list(_VALUES),
        "primary_tok_s_cv": _CV,
        "samples": 3,
    }
    stat.update(changes)
    return stat


def _write(
    root: Path,
    stat: object = None,
    name: str = "010101",
    case: str = "decode_b8",
    side: str = "baseline",
) -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    comparison = {"metrics": {case: {side: _stat() if stat is None else stat}}}
    (folder / "comparison.json").write_text(json.dumps(comparison), encoding="utf-8")


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_matching_block_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_an_even_count_takes_the_mean_of_the_middle(tmp_path: Path) -> None:
    _write(
        tmp_path,
        _stat(primary_tok_s=25.0, primary_tok_s_values=[10.0, 20.0, 30.0, 40.0],
              samples=4, primary_tok_s_cv=0.0),
    )
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "primary_tok_s_cv" in rows[0]


def test_a_headline_that_is_not_the_middle_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _stat(primary_tok_s=79.2))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010101" in rows[0]
    assert "decode_b8" in rows[0]
    assert "middle is 20.0" in rows[0]


def test_a_sample_count_that_is_not_the_length_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _stat(samples=8))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "counts 8 samples" in rows[0]


def test_a_cv_that_is_not_the_spread_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _stat(primary_tok_s_cv=0.01))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "spread" in rows[0]


def test_all_three_failures_are_reported_separately(tmp_path: Path) -> None:
    _write(tmp_path, _stat(primary_tok_s=1.0, samples=9, primary_tok_s_cv=0.5))
    assert len(arm(tmp_path)) == 3


def test_a_missing_series_is_silent(tmp_path: Path) -> None:
    stat = _stat(primary_tok_s=99.0)
    del stat["primary_tok_s_values"]
    _write(tmp_path, stat)
    assert arm(tmp_path) == []


def test_an_empty_series_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _stat(primary_tok_s=99.0, primary_tok_s_values=[]))
    assert arm(tmp_path) == []


def test_a_series_of_strings_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _stat(primary_tok_s=99.0, primary_tok_s_values=["10", "20"]))
    assert arm(tmp_path) == []


def test_a_boolean_in_the_series_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _stat(primary_tok_s=99.0, primary_tok_s_values=[True, 20.0]))
    assert arm(tmp_path) == []


def test_a_missing_headline_is_silent(tmp_path: Path) -> None:
    stat = _stat(samples=9, primary_tok_s_cv=0.5)
    del stat["primary_tok_s"]
    _write(tmp_path, stat)
    assert len(arm(tmp_path)) == 2


def test_a_block_without_a_cv_is_silent(tmp_path: Path) -> None:
    stat = _stat(samples=9)
    del stat["primary_tok_s_cv"]
    _write(tmp_path, stat)
    assert len(arm(tmp_path)) == 1


def test_a_zero_mean_has_no_cv(tmp_path: Path) -> None:
    _write(
        tmp_path,
        _stat(primary_tok_s=0.0, primary_tok_s_values=[0.0], samples=1,
              primary_tok_s_cv=0.0),
    )
    assert arm(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "010101"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps([1]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_metrics_block_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "010101"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({"metrics": [1]}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_case_and_side_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path)
    _write(tmp_path, _stat(primary_tok_s=99.0), side="candidate")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "candidate" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_primary_tok_s_is_the_middle_of_its_own_series_unbound(root)" in text
    assert "bad_gate_primary_tok_s_is_the_middle_of_its_own_series" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "headline throughput is not the middle of the series" in text
