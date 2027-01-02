"""Tests for the gate argv entry-point arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _gate_argv_script_unbound as arm  # noqa: E402


def _gate(root: Path, run: str, argv) -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    document = {"run_id": run, "provenance": {"argv": argv}}
    (gate / "comparison.json").write_text(json.dumps(document), encoding="utf-8")
    return root


def _script(root: Path, rel: str = "scripts/run_gate.py") -> Path:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("print('ok')\n", encoding="utf-8")
    return root


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_entry_point_on_the_tree_is_silent(tmp_path: Path) -> None:
    _script(tmp_path)
    _gate(tmp_path, "155022", ["scripts/run_gate.py", "--rounds", "4"])
    assert arm(tmp_path) == []


def test_a_missing_entry_point_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "155022", ["scripts/run_gate.py", "--rounds", "4"])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/155022/comparison.json" in rows[0]
    assert "scripts/run_gate.py" in rows[0]


def test_an_argv_string_is_split(tmp_path: Path) -> None:
    _script(tmp_path)
    _gate(tmp_path, "155022", "scripts/run_gate.py --rounds 4")
    assert arm(tmp_path) == []


def test_an_absolute_entry_point_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "155022", ["/usr/bin/python3", "x.py"])
    assert arm(tmp_path) == []


def test_an_entry_point_without_a_suffix_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "155022", ["python", "scripts/run_gate.py"])
    assert arm(tmp_path) == []


def test_an_empty_argv_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "155022", [])
    assert arm(tmp_path) == []


def test_a_missing_argv_is_silent(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "155022"
    gate.mkdir(parents=True)
    (gate / "comparison.json").write_text(json.dumps({"run_id": "155022"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_provenance_is_silent(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "155022"
    gate.mkdir(parents=True)
    (gate / "comparison.json").write_text(json.dumps({"provenance": None}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_string_entry_point_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "155022", [7, "--rounds", "4"])
    assert arm(tmp_path) == []


def test_a_path_escaping_the_root_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "155022", ["../scripts/run_gate.py"])
    assert arm(tmp_path) == []


def test_a_non_mapping_document_is_silent(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "155022"
    gate.mkdir(parents=True)
    (gate / "comparison.json").write_text(json.dumps([1]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_gate_is_silent(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "155022"
    gate.mkdir(parents=True)
    (gate / "comparison.json").write_text("{oops", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_offending_gate_gets_its_own_row(tmp_path: Path) -> None:
    _script(tmp_path)
    _gate(tmp_path, "111111", ["scripts/run_gate.py"])
    _gate(tmp_path, "222222", ["scripts/gone.py"])
    _gate(tmp_path, "333333", ["scripts/also_gone.py"])
    rows = arm(tmp_path)
    assert len(rows) == 2
    assert rows[0].startswith("gates/222222/comparison.json")
    assert rows[1].startswith("gates/333333/comparison.json")


def test_the_row_names_the_missing_script(tmp_path: Path) -> None:
    _gate(tmp_path, "155022", ["benchmarks/run_gate.py", "--accuracy"])
    assert "benchmarks/run_gate.py" in arm(tmp_path)[0]
