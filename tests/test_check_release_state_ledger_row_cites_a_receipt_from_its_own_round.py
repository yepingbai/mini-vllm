"""Tests for the ledger row cites its own round's receipt arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _ledger_row_cites_a_receipt_from_its_own_round_unbound as arm  # noqa: E402


def _row(root: Path, name: str, payload) -> None:
    folder = root / "benchmarks" / "ledger"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps(payload), encoding="utf-8")


def _cited(run: str, name: str = "no_gate.json") -> str:
    return f"benchmarks/results/gates/{run}/{name}"


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_ledger_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_row_without_a_pointer_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "104629", {"run_id": "104629"})
    assert arm(tmp_path) == []


def test_a_pointer_outside_the_gates_tree_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "104629", {"gate_artifact": "benchmarks/results/dashboard/dashboard.json"})
    assert arm(tmp_path) == []


def test_a_pointer_that_stops_at_the_gates_directory_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "104629", {"gate_artifact": "benchmarks/results/gates"})
    assert arm(tmp_path) == []


def test_a_row_citing_its_own_receipt_is_silent(tmp_path: Path) -> None:
    _row(tmp_path, "104629", {"gate_artifact": _cited("104629")})
    assert arm(tmp_path) == []


def test_a_retry_may_cite_its_own_directory(tmp_path: Path) -> None:
    _row(tmp_path, "012003-r2", {"gate_artifact": _cited("012003-r2")})
    assert arm(tmp_path) == []


def test_a_retry_may_cite_its_base_round(tmp_path: Path) -> None:
    _row(tmp_path, "012003-r2", {"gate_artifact": _cited("012003")})
    assert arm(tmp_path) == []


def test_a_gate_verdict_pointer_is_read_too(tmp_path: Path) -> None:
    _row(tmp_path, "104629", {"gate_artifact": _cited("104630", "gate.json")})
    assert len(arm(tmp_path)) == 1


def test_a_row_citing_another_round_is_reported(tmp_path: Path) -> None:
    _row(tmp_path, "104629", {"gate_artifact": _cited("104602")})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "104629" in bad[0] and "104602" in bad[0]


def test_surrounding_space_is_not_a_difference(tmp_path: Path) -> None:
    _row(tmp_path, "104629", {"gate_artifact": " " + _cited("104629") + " "})
    assert arm(tmp_path) == []


def test_a_cited_receipt_that_names_the_row_round_is_accepted(tmp_path: Path) -> None:
    _row(tmp_path, "081008", {"gate_artifact": _cited("bundle", "row.json")})
    folder = tmp_path / "benchmarks" / "results" / "gates" / "bundle"
    folder.mkdir(parents=True)
    (folder / "row.json").write_text(json.dumps({"run_id": "081008"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_string_pointer_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "104629", {"gate_artifact": 104629})
    assert arm(tmp_path) == []


def test_a_list_shaped_row_is_ignored(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "ledger"
    folder.mkdir(parents=True)
    (folder / "104629.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_grandfathered_batch_stays_silent(tmp_path: Path) -> None:
    for run in ("160133", "162206", "163340"):
        _row(tmp_path, run, {"gate_artifact": _cited("153703")})
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_ledger_row_cites_a_receipt_from_its_own_round_unbound(root)" in text
    assert "bad_ledger_row_cites_a_receipt_from_its_own_round" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a ledger row cites another round's receipt" in text
