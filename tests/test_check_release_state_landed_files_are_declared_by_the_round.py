"""Tests for the landed-files arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _landed_files_are_declared_by_the_round_unbound as arm  # noqa: E402


def _write(root: Path, run: str, landed, declared, *, gate: bool = False) -> None:
    g = root / "benchmarks" / "results" / "gates" / run
    g.mkdir(parents=True, exist_ok=True)
    decision = {"run_id": run, "tl": "agent1",
                "approved": {"id": f"{run}-lane1", "landed": {"commit": "a" * 40, "files": landed}}}
    (g / "proposals_decision.json").write_text(json.dumps(decision), encoding="utf-8")
    name = "gate.json" if gate else "no_gate.json"
    (g / name).write_text(json.dumps({"run_id": run, "changed_files": declared}), encoding="utf-8")


def test_no_gate_directories_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_landed_file_that_is_declared_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "060000", ["scripts/a.py"], ["scripts/a.py", "docs/x.md"])
    assert arm(tmp_path) == []


def test_a_landed_file_missing_from_changed_files_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "060000", ["scripts/a.py", "scripts/b.py"], ["scripts/a.py"])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "scripts/b.py" in rows[0]
    assert "060000" in rows[0]


def test_each_undeclared_landed_file_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "060000", ["a.py", "b.py", "c.py"], ["a.py"])
    assert len(arm(tmp_path)) == 2


def test_a_gate_round_is_read_from_gate_json(tmp_path: Path) -> None:
    _write(tmp_path, "060000", ["scripts/a.py"], ["scripts/a.py"], gate=True)
    assert arm(tmp_path) == []


def test_a_gate_round_with_an_undeclared_file_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "060000", ["scripts/a.py"], ["scripts/z.py"], gate=True)
    assert len(arm(tmp_path)) == 1


def test_no_gate_wins_over_a_gate_file(tmp_path: Path) -> None:
    _write(tmp_path, "060000", ["scripts/a.py"], ["scripts/a.py"])
    g = tmp_path / "benchmarks" / "results" / "gates" / "060000"
    (g / "gate.json").write_text(json.dumps({"changed_files": []}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_round_without_a_record_is_out_of_scope(tmp_path: Path) -> None:
    g = tmp_path / "benchmarks" / "results" / "gates" / "060000"
    g.mkdir(parents=True)
    (g / "proposals_decision.json").write_text(
        json.dumps({"approved": {"landed": {"files": ["a.py"]}}}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_decision_without_landed_files_is_out_of_scope(tmp_path: Path) -> None:
    g = tmp_path / "benchmarks" / "results" / "gates" / "060000"
    g.mkdir(parents=True)
    (g / "proposals_decision.json").write_text(
        json.dumps({"approved": {"id": "x"}}), encoding="utf-8")
    (g / "no_gate.json").write_text(json.dumps({"changed_files": []}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_list_shaped_decision_is_out_of_scope(tmp_path: Path) -> None:
    g = tmp_path / "benchmarks" / "results" / "gates" / "060000"
    g.mkdir(parents=True)
    (g / "proposals_decision.json").write_text(json.dumps([{"id": "x"}]), encoding="utf-8")
    (g / "no_gate.json").write_text(json.dumps({"changed_files": []}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_empty_landed_list_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "060000", [], ["scripts/a.py"])
    assert arm(tmp_path) == []


def test_a_non_string_landed_entry_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, "060000", [1, None], [])
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, "060000", ["scripts/a.py"], ["scripts/a.py"])
    g = tmp_path / "benchmarks" / "results" / "gates" / "060000"
    (g / "no_gate.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_decision_is_out_of_scope(tmp_path: Path) -> None:
    g = tmp_path / "benchmarks" / "results" / "gates" / "060000"
    g.mkdir(parents=True)
    (g / "proposals_decision.json").write_text("{", encoding="utf-8")
    (g / "no_gate.json").write_text(json.dumps({"changed_files": []}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_record_without_a_changed_file_list_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, "060000", ["scripts/a.py"], [])
    g = tmp_path / "benchmarks" / "results" / "gates" / "060000"
    (g / "no_gate.json").write_text(json.dumps({"run_id": "060000"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_older_round_citing_artifacts_still_agrees(tmp_path: Path) -> None:
    _write(tmp_path, "060000",
           ["scripts/a.py", "benchmarks/results/gates/060000/no_gate.json"],
           ["scripts/a.py", "benchmarks/results/gates/060000/no_gate.json"])
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_landed_files_are_declared_by_the_round_unbound(root)" in text
    assert "bad_landed_files_are_declared_by_the_round" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a decision lands a file the round's changed_files does not declare" in text
