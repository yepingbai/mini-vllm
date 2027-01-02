"""Tests for the gate-config-vs-ledger-row-config arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_config_is_the_rows_config_unbound as arm,
)

_CONFIG = {"rounds": 4, "threads": 8, "prefix_cache": False}
_ROW_CONFIG = dict(_CONFIG)


def _write(
    root: Path,
    gate_config: object = None,
    row_config: object = None,
    name: str = "010101",
) -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    comparison = {"config": _CONFIG if gate_config is None else gate_config}
    (folder / "comparison.json").write_text(json.dumps(comparison), encoding="utf-8")
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    row = {"config": _ROW_CONFIG if row_config is None else row_config}
    (ledger / f"{name}.json").write_text(json.dumps(row), encoding="utf-8")


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_matching_pair_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_differing_value_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"rounds": 2, "threads": 8, "prefix_cache": False})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010101" in rows[0]
    assert "rounds: gate 2 over row 4" in rows[0]


def test_a_key_only_the_gate_states_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"rounds": 4, "threads": 8, "prefix_cache": False, "sentinel_cases": 6})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "sentinel_cases: gate 6 over row null" in rows[0]


def test_a_key_only_the_row_states_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, row_config={"rounds": 4, "threads": 8, "prefix_cache": False, "cooldown": 5.0})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "cooldown: gate null over row 5.0" in rows[0]


def test_every_drifted_key_is_named_in_one_entry(tmp_path: Path) -> None:
    _write(tmp_path, {"rounds": 2, "threads": 4, "prefix_cache": False})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "rounds: gate 2 over row 4" in rows[0]
    assert "threads: gate 4 over row 8" in rows[0]


def test_a_gate_without_a_config_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "020202"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({"metrics": {}}), encoding="utf-8")
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    (tmp_path / "benchmarks" / "ledger" / "020202.json").write_text(
        json.dumps({"config": {"rounds": 9}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_gate_config_that_is_not_a_mapping_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, ["rounds"])
    assert arm(tmp_path) == []


def test_a_gate_without_a_ledger_row_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "030303"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({"config": _CONFIG}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_ledger_row_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "040404"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({"config": _CONFIG}), encoding="utf-8")
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "040404.json").write_text(json.dumps([1]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_row_without_a_config_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, row_config={})
    (tmp_path / "benchmarks" / "ledger" / "010101.json").write_text(
        json.dumps({"run_id": "010101"}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_row_config_that_is_not_a_mapping_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, row_config=[["rounds", 4]])
    assert arm(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "050505"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps([1]), encoding="utf-8")
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "050505.json").write_text(json.dumps({"config": _CONFIG}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_comparison_that_is_not_json_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "060606"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "060606.json").write_text(json.dumps({"config": _CONFIG}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_row_that_is_not_json_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "070707"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({"config": _CONFIG}), encoding="utf-8")
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "070707.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_gate_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path)
    _write(tmp_path, {"rounds": 1, "threads": 8, "prefix_cache": False}, name="080808")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "080808" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_config_is_the_rows_config_unbound(root)" in text
    assert "bad_gate_config_is_the_rows_config" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "ledger row does not" in text
