"""Tests for the ledger row suite echo arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _ledger_row_suite_matches_the_record_beside_its_receipt_unbound as arm  # noqa: E402


def _row(root: Path, name: str, payload) -> None:
    folder = root / "benchmarks" / "ledger"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps(payload), encoding="utf-8")


def _record(root: Path, run: str, payload) -> None:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pytest.json").write_text(json.dumps(payload), encoding="utf-8")


def _pointer(run: str) -> str:
    return f"benchmarks/results/gates/{run}/no_gate.json"


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_ledger_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_row_without_a_suite_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "110048", {"gate_artifact": _pointer("110048")})
    _record(tmp_path, "110048", {"passed": 4307})
    assert arm(tmp_path) == []


def test_a_row_without_a_pointer_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "110048", {"test_suite": {"passed": 4307}})
    assert arm(tmp_path) == []


def test_a_row_whose_record_is_missing_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "110048", {"gate_artifact": _pointer("110048"), "test_suite": {"passed": 1}})
    assert arm(tmp_path) == []


def test_matching_counts_are_silent(tmp_path: Path) -> None:
    _row(tmp_path, "110048",
         {"gate_artifact": _pointer("110048"), "test_suite": {"passed": 4307, "failed": 0}})
    _record(tmp_path, "110048", {"passed": 4307, "failed": 0})
    assert arm(tmp_path) == []


def test_a_different_passed_count_is_reported(tmp_path: Path) -> None:
    _row(tmp_path, "110048", {"gate_artifact": _pointer("110048"), "test_suite": {"passed": 4307}})
    _record(tmp_path, "110048", {"passed": 4300})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "110048" in bad[0] and "4307" in bad[0]


def test_a_different_failed_count_is_reported(tmp_path: Path) -> None:
    _row(tmp_path, "110048",
         {"gate_artifact": _pointer("110048"), "test_suite": {"passed": 4307, "failed": 2}})
    _record(tmp_path, "110048", {"passed": 4307, "failed": 0})
    assert len(arm(tmp_path)) == 1


def test_a_different_file_count_is_reported(tmp_path: Path) -> None:
    _row(tmp_path, "110048",
         {"gate_artifact": _pointer("110048"), "test_suite": {"files": 273}})
    _record(tmp_path, "110048", {"files": 272})
    assert len(arm(tmp_path)) == 1


def test_a_count_only_one_side_states_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "110048",
         {"gate_artifact": _pointer("110048"), "test_suite": {"files": 273, "passed": 5}})
    _record(tmp_path, "110048", {"passed": 5})
    assert arm(tmp_path) == []


def test_a_boolean_count_is_not_a_count(tmp_path: Path) -> None:
    _row(tmp_path, "110048",
         {"gate_artifact": _pointer("110048"), "test_suite": {"passed": True}})
    _record(tmp_path, "110048", {"passed": 1})
    assert arm(tmp_path) == []


def test_a_record_that_will_not_parse_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "110048", {"gate_artifact": _pointer("110048"), "test_suite": {"passed": 1}})
    folder = tmp_path / "benchmarks" / "results" / "gates" / "110048"
    folder.mkdir(parents=True)
    (folder / "pytest.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_list_shaped_row_is_ignored(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "ledger"
    folder.mkdir(parents=True)
    (folder / "110048.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_grandfathered_batch_stays_silent(tmp_path: Path) -> None:
    for run in ("160133", "162206", "163340"):
        _row(tmp_path, run, {"gate_artifact": _pointer("153703"), "test_suite": {"passed": 3235}})
    _record(tmp_path, "153703", {"passed": 3217})
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_ledger_row_suite_matches_the_record_beside_its_receipt_unbound(root)" in text
    assert "bad_ledger_row_suite_matches_the_record_beside_its_receipt" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a ledger row's suite counts differ from the record beside its receipt" in text
