"""Tests for the ledger decision / receipt kind arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _ledger_decision_names_the_receipt_kind_unbound as arm  # noqa: E402


def _row(root: Path, name: str, payload) -> None:
    folder = root / "benchmarks" / "ledger"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps(payload), encoding="utf-8")


def _pointer(run: str, name: str) -> str:
    return f"benchmarks/results/gates/{run}/{name}"


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_ledger_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_row_without_a_decision_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "114225", {"gate_artifact": _pointer("114225", "gate.json")})
    assert arm(tmp_path) == []


def test_a_row_without_a_pointer_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "114225", {"decision": "rejected"})
    assert arm(tmp_path) == []


def test_a_pointer_naming_another_file_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "114225", {"decision": "accepted", "gate_artifact": _pointer("114225", "comparison.json")})
    assert arm(tmp_path) == []


def test_an_acceptance_citing_the_gate_receipt_is_silent(tmp_path: Path) -> None:
    _row(tmp_path, "114225", {"decision": "accepted", "gate_artifact": _pointer("114225", "gate.json")})
    assert arm(tmp_path) == []


def test_a_rejection_citing_the_tooling_receipt_is_silent(tmp_path: Path) -> None:
    _row(tmp_path, "114225", {"decision": "rejected", "gate_artifact": _pointer("114225", "no_gate.json")})
    assert arm(tmp_path) == []


def test_a_timeout_citing_the_tooling_receipt_is_silent(tmp_path: Path) -> None:
    _row(tmp_path, "114225", {"decision": "timeout", "gate_artifact": _pointer("114225", "no_gate.json")})
    assert arm(tmp_path) == []


def test_an_acceptance_citing_the_tooling_receipt_is_reported(tmp_path: Path) -> None:
    _row(tmp_path, "114225", {"decision": "accepted", "gate_artifact": _pointer("114225", "no_gate.json")})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "114225" in bad[0]


def test_a_rejection_citing_the_gate_receipt_is_reported(tmp_path: Path) -> None:
    _row(tmp_path, "114225", {"decision": "rejected", "gate_artifact": _pointer("114225", "gate.json")})
    assert len(arm(tmp_path)) == 1


def test_the_head_word_is_read_past_prose(tmp_path: Path) -> None:
    _row(tmp_path, "114225",
         {"decision": "rejected (gate-inert tooling landing)", "gate_artifact": _pointer("114225", "no_gate.json")})
    assert arm(tmp_path) == []


def test_a_blank_decision_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "114225", {"decision": "  ", "gate_artifact": _pointer("114225", "gate.json")})
    assert arm(tmp_path) == []


def test_a_list_shaped_row_is_ignored(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "ledger"
    folder.mkdir(parents=True)
    (folder / "114225.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_one_contradiction_among_agreeing_rows_is_one_finding(tmp_path: Path) -> None:
    _row(tmp_path, "114225", {"decision": "rejected", "gate_artifact": _pointer("114225", "no_gate.json")})
    _row(tmp_path, "114226", {"decision": "accepted", "gate_artifact": _pointer("114226", "gate.json")})
    _row(tmp_path, "114227", {"decision": "accepted", "gate_artifact": _pointer("114227", "no_gate.json")})
    assert len(arm(tmp_path)) == 1


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_ledger_decision_names_the_receipt_kind_unbound(root)" in text
    assert "bad_ledger_decision_names_the_receipt_kind" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a ledger row's outcome does not match the receipt it cites" in text
