"""Tests for the gate-registry aggregate arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _gate_registry_totals_its_entries_unbound as arm  # noqa: E402


def _write(root: Path, doc) -> None:
    d = root / "benchmarks" / "results"
    d.mkdir(parents=True, exist_ok=True)
    (d / "gate_registry.json").write_text(json.dumps(doc), encoding="utf-8")


def _doc(entries, by_decision=None, summary=None):
    doc = {"entries": entries}
    if by_decision is not None:
        doc["by_decision"] = by_decision
    if summary is not None:
        doc["summary"] = summary
    return doc


def _row(decision="rejected", status="not_assessed"):
    return {"run_id": "r1", "decision": decision, "status": status}


def test_no_registry_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_consistent_registry_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _doc([_row(), _row("accepted", "measured_clean")],
                          {"rejected": {"not_assessed": 1}, "accepted": {"measured_clean": 1}},
                          {"entries": 2}))
    assert arm(tmp_path) == []


def test_a_cell_that_overcounts_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _doc([_row()], {"rejected": {"not_assessed": 2}}))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "rejected/not_assessed" in rows[0]


def test_a_cell_absent_from_the_rows_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _doc([_row()], {"timeout": {"measured_clean": 1}}))
    assert len(arm(tmp_path)) == 1


def test_a_summary_count_that_differs_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _doc([_row()], summary={"entries": 5}))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "summarises" in rows[0]


def test_a_string_total_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, _doc([_row()], {"rejected": {"not_assessed": "1"}}))
    assert arm(tmp_path) == []


def test_a_boolean_summary_count_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, _doc([_row()], summary={"entries": True}))
    assert arm(tmp_path) == []


def test_a_row_without_a_decision_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, _doc([{"status": "not_assessed"}], {"rejected": {"not_assessed": 0}}))
    assert arm(tmp_path) == []


def test_a_non_dict_row_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, _doc(["junk"], {"rejected": {"not_assessed": 0}}))
    assert arm(tmp_path) == []


def test_a_registry_without_entries_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, {"by_decision": {"rejected": {"not_assessed": 1}}})
    assert arm(tmp_path) == []


def test_a_registry_without_a_cross_tab_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _doc([_row()]))
    assert arm(tmp_path) == []


def test_an_unreadable_registry_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results"
    d.mkdir(parents=True)
    (d / "gate_registry.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_wrong_cell_is_reported_separately(tmp_path: Path) -> None:
    _write(tmp_path, _doc(
        [_row()],
        {"rejected": {"not_assessed": 9}, "timeout": {"not_assessed": 9}},
        {"entries": 9},
    ))
    assert len(arm(tmp_path)) == 3


def test_the_summary_count_may_be_absent(tmp_path: Path) -> None:
    _write(tmp_path, _doc([_row()], {"rejected": {"not_assessed": 1}}))
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_registry_totals_its_entries_unbound(root)" in text
    assert "bad_gate_registry_totals_its_entries" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "the gate registry's totals do not equal the entries it lists" in text
