"""Tests for the consistency-rule-is-the-one-its-bar-enforces arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_consistency_rule_is_the_one_its_bar_enforces_unbound as arm,
)


def _write(root: Path, block: object, name: str = "020720") -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "comparison.json").write_text(
        json.dumps({"config": {"consistency": block}}), encoding="utf-8"
    )


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_whole_block_the_archive_declares_is_silent(tmp_path: Path) -> None:
    _write(
        tmp_path,
        {"enforced": True, "enabled": True, "rule": "median", "threshold": 1.0},
    )
    assert arm(tmp_path) == []


def test_a_config_without_the_block_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "020720"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"config": {"threads": 8}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_consistency_block_that_is_not_a_mapping_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, ["median", 1.0])
    assert arm(tmp_path) == []


def test_a_round_without_a_config_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "020720"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"kind": "gate"}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_missing_rule_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"threshold": 1.0})
    assert arm(tmp_path) == []


def test_a_null_rule_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"rule": None})
    assert arm(tmp_path) == []


def test_the_median_rule_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"rule": "median"})
    assert arm(tmp_path) == []


def test_another_rule_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"rule": "min"})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "'min'" in bad[0]
    assert "median of the samples it archives" in bad[0]


def test_a_numeric_rule_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"rule": 1})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "consistency rule" in bad[0]


def test_the_declared_floor_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"threshold": 1.0})
    assert arm(tmp_path) == []


def test_a_floor_below_one_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"threshold": 0.99})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "consistency floor" in bad[0]
    assert "0.99" in bad[0]


def test_a_floor_of_zero_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"threshold": 0})
    assert len(arm(tmp_path)) == 1


def test_a_floor_that_is_a_string_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"threshold": "1.0"})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "'1.0'" in bad[0]


def test_a_floor_that_is_a_boolean_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"threshold": True})
    assert len(arm(tmp_path)) == 1


def test_a_missing_floor_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"rule": "median"})
    assert arm(tmp_path) == []


def test_a_null_floor_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"threshold": None})
    assert arm(tmp_path) == []


def test_enforced_and_not_enabled_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"enforced": True, "enabled": False})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "enforced" in bad[0]
    assert "not enabled" in bad[0]


def test_enforced_and_enabled_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"enforced": True, "enabled": True})
    assert arm(tmp_path) == []


def test_unmeasured_and_not_enabled_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"enforced": None, "enabled": False})
    assert arm(tmp_path) == []


def test_disabled_and_disabled_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"enforced": False, "enabled": False})
    assert arm(tmp_path) == []


def test_two_contradictions_in_one_gate_are_both_reported(tmp_path: Path) -> None:
    _write(
        tmp_path,
        {"enforced": True, "enabled": False, "rule": "mean", "threshold": 0.5},
    )
    bad = arm(tmp_path)
    assert len(bad) == 3
    assert all("gates/020720/comparison.json" in line for line in bad)


def test_an_unreadable_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "020720"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_consistency_rule_is_the_one_its_bar_enforces_unbound(root)" in text
    assert "bad_gate_consistency_rule_is_the_one_its_bar_enforces" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate declares a consistency rule its own bar does not hold" in text
