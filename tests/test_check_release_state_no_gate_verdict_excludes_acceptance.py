"""Tests for the no-gate-vs-acceptance arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _no_gate_verdict_excludes_acceptance_unbound as arm  # noqa: E402


def _run(root: Path, run: str, decision=None, artifact: bool = True) -> None:
    if artifact:
        gate = root / "benchmarks" / "results" / "gates" / run
        gate.mkdir(parents=True, exist_ok=True)
        (gate / "no_gate.json").write_text(json.dumps({"cycle": run}), encoding="utf-8")
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    row: dict = {"run_id": run}
    if decision is not None:
        row["decision"] = decision
    (ledger / f"{run}.json").write_text(json.dumps(row), encoding="utf-8")


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_rejected_no_gate_round_is_silent(tmp_path: Path) -> None:
    _run(tmp_path, "210438", "rejected")
    assert arm(tmp_path) == []


def test_a_timeout_no_gate_round_is_silent(tmp_path: Path) -> None:
    _run(tmp_path, "210438", "timeout")
    assert arm(tmp_path) == []


def test_an_inconclusive_no_gate_round_is_silent(tmp_path: Path) -> None:
    _run(tmp_path, "210438", "inconclusive")
    assert arm(tmp_path) == []


def test_an_accepted_no_gate_round_is_reported(tmp_path: Path) -> None:
    _run(tmp_path, "210438", "accepted")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "210438" in rows[0]
    assert "no_gate.json" in rows[0]


def test_a_no_gate_without_a_ledger_row_is_out_of_scope(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "210438"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text("{}", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_row_without_a_decision_is_out_of_scope(tmp_path: Path) -> None:
    _run(tmp_path, "210438", None)
    assert arm(tmp_path) == []


def test_an_unreadable_row_is_out_of_scope(tmp_path: Path) -> None:
    _run(tmp_path, "210438", "rejected")
    (tmp_path / "benchmarks" / "ledger" / "210438.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_row_that_is_not_an_object_is_out_of_scope(tmp_path: Path) -> None:
    _run(tmp_path, "210438", "rejected")
    (tmp_path / "benchmarks" / "ledger" / "210438.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_upper_case_decision_is_not_the_word(tmp_path: Path) -> None:
    _run(tmp_path, "210438", "ACCEPTED")
    assert arm(tmp_path) == []


def test_a_gate_verdict_beside_the_row_is_out_of_scope(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "210438"
    gate.mkdir(parents=True)
    (gate / "gate.json").write_text("{}", encoding="utf-8")
    _run(tmp_path, "210438", "accepted", artifact=False)
    assert arm(tmp_path) == []


def test_each_offending_run_is_reported_separately(tmp_path: Path) -> None:
    _run(tmp_path, "210438", "accepted")
    _run(tmp_path, "210439", "accepted")
    rows = arm(tmp_path)
    assert len(rows) == 2
    assert any("210438" in row for row in rows)
    assert any("210439" in row for row in rows)


def test_a_clean_run_does_not_hide_an_offending_one(tmp_path: Path) -> None:
    _run(tmp_path, "210438", "rejected")
    _run(tmp_path, "210439", "accepted")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "210439" in rows[0]


def test_the_row_is_read_from_the_directory_name(tmp_path: Path) -> None:
    _run(tmp_path, "210438", "accepted")
    row = json.loads((tmp_path / "benchmarks" / "ledger" / "210438.json").read_text())
    assert row["run_id"] == "210438"
    assert "210438" in arm(tmp_path)[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_no_gate_verdict_excludes_acceptance_unbound(root)" in text
    assert "bad_no_gate_verdict_excludes_acceptance" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a round that recorded no gate is filed as accepted" in text
