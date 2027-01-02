"""Tests for the registry summary/status-table arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_registry_summary_matches_its_status_table_unbound as arm,
)


def _write(root: Path, by_status, summary) -> None:
    d = root / "benchmarks" / "results"
    d.mkdir(parents=True, exist_ok=True)
    (d / "gate_registry.json").write_text(
        json.dumps({"by_status": by_status, "summary": summary}), encoding="utf-8"
    )


def _status(clean=1, unstable=0, not_assessed=0, true_unmeasured=0):
    return {
        "measured_clean": clean,
        "measured_unstable": unstable,
        "not_assessed": not_assessed,
        "recorded_true_unmeasured": true_unmeasured,
        "contradiction": 0,
        "recorded_false_unmeasured": 0,
    }


def _summary(clean=1, unstable=0, not_assessed=0, true_unmeasured=0, entries=1):
    return {
        "entries": entries,
        "gates_assessed_clean": clean,
        "measured_unstable": unstable,
        "not_assessed": not_assessed,
        "recorded_true_unmeasured": true_unmeasured,
    }


def test_no_registry_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_agreeing_counts_are_silent(tmp_path: Path) -> None:
    _write(tmp_path, _status(clean=3, unstable=2, not_assessed=5, true_unmeasured=1),
           _summary(clean=3, unstable=2, not_assessed=5, true_unmeasured=1, entries=11))
    assert arm(tmp_path) == []


def test_a_clean_count_that_differs_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _status(clean=3), _summary(clean=4, entries=3))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates_assessed_clean" in rows[0]


def test_an_unstable_count_that_differs_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _status(clean=0, unstable=2), _summary(clean=0, unstable=3, entries=2))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "measured_unstable" in rows[0]


def test_a_not_assessed_count_that_differs_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _status(clean=0, not_assessed=5), _summary(clean=0, not_assessed=6, entries=5))
    assert len(arm(tmp_path)) == 1


def test_a_true_unmeasured_count_that_differs_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _status(clean=0, true_unmeasured=1), _summary(clean=0, true_unmeasured=2, entries=1))
    assert len(arm(tmp_path)) == 1


def test_a_status_table_that_does_not_sum_to_the_entry_count_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _status(clean=1, unstable=1), _summary(clean=1, unstable=1, entries=9))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "sums to" in rows[0]


def test_each_wrong_figure_is_reported_separately(tmp_path: Path) -> None:
    _write(tmp_path, _status(clean=1, unstable=1), _summary(clean=5, unstable=6, entries=2))
    assert len(arm(tmp_path)) == 2


def test_a_missing_status_is_out_of_scope(tmp_path: Path) -> None:
    by_status = _status()
    by_status.pop("measured_unstable")
    _write(tmp_path, by_status, _summary(entries=1))
    assert arm(tmp_path) == []


def test_a_missing_summary_figure_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, _status(clean=3), {"entries": 3})
    assert arm(tmp_path) == []


def test_a_string_count_is_out_of_scope(tmp_path: Path) -> None:
    by_status = _status(clean=3)
    by_status["measured_clean"] = "3"
    _write(tmp_path, by_status, _summary(clean=3, entries=3))
    assert arm(tmp_path) == []


def test_a_boolean_count_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, _status(clean=1), _summary(clean=True, entries=1))
    assert arm(tmp_path) == []


def test_an_incomplete_status_table_skips_the_sum_check(tmp_path: Path) -> None:
    by_status = _status(clean=1)
    by_status["contradiction"] = "n/a"
    _write(tmp_path, by_status, _summary(clean=1, entries=99))
    assert arm(tmp_path) == []


def test_a_registry_without_the_two_blocks_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results"
    d.mkdir(parents=True)
    (d / "gate_registry.json").write_text(json.dumps({"entries": []}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_registry_summary_matches_its_status_table_unbound(root)" in text
    assert "bad_gate_registry_summary_matches_its_status_table" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "the gate registry's summary and its status table state different counts" in text
