"""Tests for the gate cycle-field identity arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _gate_cycle_field_identity_unbound as arm  # noqa: E402


def _document(root: Path, run: str, cycle=None, name: str = "no_gate.json") -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    document: dict = {"run_id": run}
    if cycle is not None:
        document["cycle"] = cycle
    (gate / name).write_text(json.dumps(document), encoding="utf-8")


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_document_without_a_cycle_is_silent(tmp_path: Path) -> None:
    _document(tmp_path, "201433")
    assert arm(tmp_path) == []


def test_a_matching_cycle_is_silent(tmp_path: Path) -> None:
    _document(tmp_path, "201433", "201433")
    assert arm(tmp_path) == []


def test_a_stale_cycle_is_reported(tmp_path: Path) -> None:
    _document(tmp_path, "201433", "200049")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "201433" in rows[0]
    assert "200049" in rows[0]


def test_the_document_name_is_reported(tmp_path: Path) -> None:
    _document(tmp_path, "201433", "200049", name="gate.json")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gate.json" in rows[0]


def test_a_pytest_record_is_read_the_same_way(tmp_path: Path) -> None:
    _document(tmp_path, "201433", "200049", name="pytest.json")
    assert len(arm(tmp_path)) == 1


def test_a_whitespace_padded_cycle_is_silent(tmp_path: Path) -> None:
    _document(tmp_path, "201433", "  201433  ")
    assert arm(tmp_path) == []


def test_an_empty_cycle_is_silent(tmp_path: Path) -> None:
    _document(tmp_path, "201433", "   ")
    assert arm(tmp_path) == []


def test_a_non_string_cycle_is_silent(tmp_path: Path) -> None:
    _document(tmp_path, "201433", 201433)
    assert arm(tmp_path) == []


def test_a_null_cycle_is_silent(tmp_path: Path) -> None:
    _document(tmp_path, "201433", None)
    assert arm(tmp_path) == []


def test_a_document_outside_a_run_directory_is_silent(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "loose.json").write_text(json.dumps({"cycle": "201433"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_json_neighbour_is_silent(tmp_path: Path) -> None:
    _document(tmp_path, "201433", "201433")
    (tmp_path / "benchmarks" / "results" / "gates" / "201433" / "note.md").write_text(
        "cycle: 200049\n", encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_two_documents_in_one_run_are_judged_separately(tmp_path: Path) -> None:
    _document(tmp_path, "201433", "201433", name="no_gate.json")
    _document(tmp_path, "201433", "200049", name="gate.json")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gate.json" in rows[0]


def test_each_mismatched_run_is_reported_separately(tmp_path: Path) -> None:
    _document(tmp_path, "201433", "200049")
    _document(tmp_path, "201434", "200050")
    rows = arm(tmp_path)
    assert len(rows) == 2
    assert any("201433" in row for row in rows)
    assert any("201434" in row for row in rows)


def test_a_matching_run_does_not_hide_a_mismatched_one(tmp_path: Path) -> None:
    _document(tmp_path, "201433", "201433")
    _document(tmp_path, "201434", "200049")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "201434" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_cycle_field_identity_unbound(root)" in text
    assert "bad_gate_cycle_field_identity" in text
    assert arm(root) == []
