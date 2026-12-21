"""Tests for the sentinel-bounds-can-still-catch-something arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_sentinel_bounds_can_still_catch_something_unbound as arm,
)


def _write(root: Path, config: object, name: str = "022249") -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "comparison.json").write_text(
        json.dumps({"config": config}), encoding="utf-8"
    )


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_bounds_the_archive_declares_are_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"sentinel_min_ratio": 0.9, "sentinel_max_cv": 0.2})
    assert arm(tmp_path) == []


def test_a_ratio_of_one_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"sentinel_min_ratio": 1.0})
    assert arm(tmp_path) == []


def test_a_ratio_of_zero_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"sentinel_min_ratio": 0})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "sentinel" in bad[0]
    assert "0" in bad[0]


def test_a_ratio_above_one_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"sentinel_min_ratio": 1.5})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "1.5" in bad[0]


def test_a_negative_ratio_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"sentinel_min_ratio": -0.9})
    assert len(arm(tmp_path)) == 1


def test_a_ratio_that_is_a_string_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"sentinel_min_ratio": "0.9"})
    assert arm(tmp_path) == []


def test_a_ratio_that_is_a_boolean_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"sentinel_min_ratio": True})
    assert arm(tmp_path) == []


def test_a_null_ratio_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"sentinel_min_ratio": None})
    assert arm(tmp_path) == []


def test_a_missing_ratio_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"sentinel_max_cv": 0.2})
    assert arm(tmp_path) == []


def test_a_spread_of_zero_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"sentinel_max_cv": 0})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "coefficient of variation" in bad[0]


def test_a_negative_spread_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"sentinel_max_cv": -0.2})
    assert len(arm(tmp_path)) == 1


def test_a_spread_above_one_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"sentinel_max_cv": 1.5})
    assert arm(tmp_path) == []


def test_a_null_spread_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"sentinel_max_cv": None})
    assert arm(tmp_path) == []


def test_a_missing_spread_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"sentinel_min_ratio": 0.9})
    assert arm(tmp_path) == []


def test_both_bounds_can_be_wrong_at_once(tmp_path: Path) -> None:
    _write(tmp_path, {"sentinel_min_ratio": 0, "sentinel_max_cv": 0})
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert all("gates/022249/comparison.json" in line for line in bad)


def test_a_gate_without_a_config_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "022249"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"kind": "gate"}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_config_that_is_not_a_mapping_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [0.9, 0.2])
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "022249"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_sentinel_bounds_can_still_catch_something_unbound(root)" in text
    assert "bad_gate_sentinel_bounds_can_still_catch_something" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate declares sentinel bounds that cannot catch anything" in text
