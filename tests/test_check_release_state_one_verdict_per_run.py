"""Tests for the one-verdict-per-round arm."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _one_verdict_per_run_unbound as arm  # noqa: E402


def _run(root: Path, run: str, gate: bool = False, no_gate: bool = False) -> None:
    d = root / "benchmarks" / "results" / "gates" / run
    d.mkdir(parents=True, exist_ok=True)
    if gate:
        (d / "gate.json").write_text("{}", encoding="utf-8")
    if no_gate:
        (d / "no_gate.json").write_text("{}", encoding="utf-8")


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_gated_round_is_silent(tmp_path: Path) -> None:
    _run(tmp_path, "213605", gate=True)
    assert arm(tmp_path) == []


def test_a_tooling_round_is_silent(tmp_path: Path) -> None:
    _run(tmp_path, "213605", no_gate=True)
    assert arm(tmp_path) == []


def test_a_directory_with_neither_file_is_silent(tmp_path: Path) -> None:
    _run(tmp_path, "050019")
    assert arm(tmp_path) == []


def test_both_files_are_reported(tmp_path: Path) -> None:
    _run(tmp_path, "213605", gate=True, no_gate=True)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "213605" in rows[0]
    assert "gate.json" in rows[0]
    assert "no_gate.json" in rows[0]


def test_another_json_beside_one_verdict_is_silent(tmp_path: Path) -> None:
    _run(tmp_path, "213605", gate=True)
    d = tmp_path / "benchmarks" / "results" / "gates" / "213605"
    (d / "pytest.json").write_text("{}", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_file_where_a_directory_belongs_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    (gates / "README.md").write_text("x", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_gate_directory_without_the_two_names_is_silent(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "gates" / "124848"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text("{}", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_directory_named_gate_json_is_not_the_file(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "gates" / "213605" / "gate.json"
    d.mkdir(parents=True)
    (d / "no_gate.json").write_text("{}", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_offending_run_is_reported_separately(tmp_path: Path) -> None:
    _run(tmp_path, "213605", gate=True, no_gate=True)
    _run(tmp_path, "213606", gate=True, no_gate=True)
    rows = arm(tmp_path)
    assert len(rows) == 2
    assert any("213605" in row for row in rows)
    assert any("213606" in row for row in rows)


def test_a_clean_run_does_not_hide_an_offending_one(tmp_path: Path) -> None:
    _run(tmp_path, "213605", gate=True)
    _run(tmp_path, "213606", gate=True, no_gate=True)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "213606" in rows[0]


def test_a_missing_gate_json_is_not_an_error(tmp_path: Path) -> None:
    _run(tmp_path, "213605")
    assert arm(tmp_path) == []


def test_the_arm_reads_directories_not_the_json_glob(tmp_path: Path) -> None:
    _run(tmp_path, "213605", gate=True, no_gate=True)
    d = tmp_path / "benchmarks" / "results" / "gates" / "213605"
    (d / "notes.txt").write_text("x", encoding="utf-8")
    assert len(arm(tmp_path)) == 1


def test_both_files_empty_still_count_as_recorded(tmp_path: Path) -> None:
    _run(tmp_path, "213605", gate=True, no_gate=True)
    assert len(arm(tmp_path)) == 1


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_one_verdict_per_run_unbound(root)" in text
    assert "bad_one_verdict_per_run" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_contradiction() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a round directory holds two contradictory verdicts" in text
