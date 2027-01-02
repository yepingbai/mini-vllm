"""Tests for the pytest run-id identity arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _pytest_run_id_identity_unbound as arm  # noqa: E402


def _record(root: Path, run: str, run_id=None, name: str = "pytest.json") -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    document: dict = {}
    if run_id is not None:
        document["run_id"] = run_id
    (gate / name).write_text(json.dumps(document), encoding="utf-8")


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_record_without_a_run_id_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "200049")
    assert arm(tmp_path) == []


def test_a_matching_id_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "200049", "200049")
    assert arm(tmp_path) == []


def test_a_stale_id_is_reported(tmp_path: Path) -> None:
    _record(tmp_path, "200049", "194703")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "200049" in rows[0]
    assert "194703" in rows[0]


def test_a_numbered_id_is_reported(tmp_path: Path) -> None:
    _record(tmp_path, "200049", "200049-r2")
    assert len(arm(tmp_path)) == 1


def test_a_timestamp_style_id_is_reported(tmp_path: Path) -> None:
    _record(tmp_path, "004224", "20261203-005207")
    assert len(arm(tmp_path)) == 1


def test_a_whitespace_padded_id_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "200049", "  200049  ")
    assert arm(tmp_path) == []


def test_an_empty_id_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "200049", "   ")
    assert arm(tmp_path) == []


def test_a_non_string_id_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "200049", 200049)
    assert arm(tmp_path) == []


def test_a_null_id_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "200049", None)
    assert arm(tmp_path) == []


def test_another_document_in_the_directory_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "200049", "20261203-005207", name="comparison.json")
    assert arm(tmp_path) == []


def test_a_gate_document_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "200049", "20261203-005207", name="gate.json")
    assert arm(tmp_path) == []


def test_the_record_is_judged_in_its_own_directory(tmp_path: Path) -> None:
    _record(tmp_path, "200049", "200049")
    _record(tmp_path, "200050", "200051")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "200050" in rows[0]


def test_each_mismatched_run_is_reported_separately(tmp_path: Path) -> None:
    _record(tmp_path, "200049", "194703")
    _record(tmp_path, "200050", "194704")
    rows = arm(tmp_path)
    assert len(rows) == 2
    assert any("200049" in row for row in rows)
    assert any("200050" in row for row in rows)


def test_a_matching_run_does_not_hide_a_mismatched_one(tmp_path: Path) -> None:
    _record(tmp_path, "200049", "200049")
    _record(tmp_path, "200050", "194703")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "200050" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_pytest_run_id_identity_unbound(root)" in text
    assert "bad_pytest_run_id_identity" in text
    assert arm(root) == []
