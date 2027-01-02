"""Tests for the run-id/cycle agreement arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _gate_run_id_matches_cycle_unbound as arm  # noqa: E402


def _document(root: Path, run: str, cycle=None, run_id=None, name: str = "no_gate.json") -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    document: dict = {}
    if cycle is not None:
        document["cycle"] = cycle
    if run_id is not None:
        document["run_id"] = run_id
    (gate / name).write_text(json.dumps(document), encoding="utf-8")


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_document_without_a_cycle_is_silent(tmp_path: Path) -> None:
    _document(tmp_path, "210438", run_id="205053")
    assert arm(tmp_path) == []


def test_a_document_without_a_run_id_is_silent(tmp_path: Path) -> None:
    _document(tmp_path, "210438", cycle="210438")
    assert arm(tmp_path) == []


def test_agreeing_fields_are_silent(tmp_path: Path) -> None:
    _document(tmp_path, "210438", "210438", "210438")
    assert arm(tmp_path) == []


def test_disagreeing_fields_are_reported(tmp_path: Path) -> None:
    _document(tmp_path, "210438", "210438", "205053")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "210438" in rows[0]
    assert "205053" in rows[0]


def test_a_stale_cycle_is_out_of_scope(tmp_path: Path) -> None:
    _document(tmp_path, "210438", "205053", "210438")
    assert arm(tmp_path) == []


def test_a_comparison_record_is_out_of_scope(tmp_path: Path) -> None:
    _document(tmp_path, "050019", "050019", "20261219-050904", name="comparison.json")
    assert arm(tmp_path) == []


def test_a_pytest_record_with_a_timestamp_run_id_is_reported(tmp_path: Path) -> None:
    _document(tmp_path, "210438", "210438", "20261219-050904", name="pytest.json")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "20261219-050904" in rows[0]


def test_an_empty_run_id_is_silent(tmp_path: Path) -> None:
    _document(tmp_path, "210438", "210438", "   ")
    assert arm(tmp_path) == []


def test_a_non_string_run_id_is_silent(tmp_path: Path) -> None:
    _document(tmp_path, "210438", "210438", 210438)
    assert arm(tmp_path) == []


def test_a_non_string_cycle_is_silent(tmp_path: Path) -> None:
    _document(tmp_path, "210438", 210438, "210438")
    assert arm(tmp_path) == []


def test_whitespace_padding_is_erased(tmp_path: Path) -> None:
    _document(tmp_path, "210438", "  210438 ", " 210438  ")
    assert arm(tmp_path) == []


def test_a_proposals_record_is_read_the_same_way(tmp_path: Path) -> None:
    _document(tmp_path, "210438", "210438", "205053", name="proposals.json")
    assert len(arm(tmp_path)) == 1


def test_two_documents_in_one_run_are_judged_separately(tmp_path: Path) -> None:
    _document(tmp_path, "210438", "210438", "210438", name="no_gate.json")
    _document(tmp_path, "210438", "210438", "205053", name="gate.json")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gate.json" in rows[0]


def test_each_disagreeing_run_is_reported_separately(tmp_path: Path) -> None:
    _document(tmp_path, "210438", "210438", "205053")
    _document(tmp_path, "210439", "210439", "205054")
    rows = arm(tmp_path)
    assert len(rows) == 2
    assert any("210438" in row for row in rows)
    assert any("210439" in row for row in rows)


def test_a_matching_run_does_not_hide_a_disagreeing_one(tmp_path: Path) -> None:
    _document(tmp_path, "210438", "210438", "210438")
    _document(tmp_path, "210439", "210439", "205054")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "210439" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_run_id_matches_cycle_unbound(root)" in text
    assert "bad_gate_run_id_matches_cycle" in text
    assert arm(root) == []
