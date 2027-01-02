"""Tests for the accuracy-files-one-case-record-per-case-it-counts arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_accuracy_files_one_case_record_per_case_it_counts_unbound as arm,
)


def _write(
    root: Path,
    filed: int = 2,
    total: object = 2,
    name: str = "010101",
    cases: object = None,
) -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    records = cases if cases is not None else [{"id": f"c{i}"} for i in range(filed)]
    (folder / "comparison.json").write_text(
        json.dumps({"accuracy": {"total": total, "cases": records}}), encoding="utf-8"
    )


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_block_that_files_what_it_counts_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_block_that_counts_nothing_and_files_nothing_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, filed=0, total=0)
    assert arm(tmp_path) == []


def test_a_case_record_it_never_counts_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, filed=3, total=2)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/010101/comparison.json" in rows[0]
    assert "counts 2 accuracy case(s) but files 3 record(s)" in rows[0]


def test_a_case_it_counts_with_no_record_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, filed=1, total=2)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "counts 2 accuracy case(s) but files 1 record(s)" in rows[0]


def test_a_block_that_counts_cases_and_files_none_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, filed=0, total=12)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "files 0 record(s)" in rows[0]


def test_every_offending_gate_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, filed=1, total=2, name="010101")
    _write(tmp_path, filed=3, total=2, name="020202")
    assert len(arm(tmp_path)) == 2


def test_a_gate_without_an_accuracy_block_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "030303"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({"config": {}}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_block_whose_cases_are_not_a_list_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, total=2, cases={"a": 1})
    assert arm(tmp_path) == []


def test_a_block_with_no_total_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "040404"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"accuracy": {"cases": [{"id": "c0"}, {"id": "c1"}]}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_total_that_is_text_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, filed=1, total="2")
    assert arm(tmp_path) == []


def test_a_boolean_total_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, filed=1, total=True)
    assert arm(tmp_path) == []


def test_a_block_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "050505"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"accuracy": [1, 2]}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "060606"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps([1]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "070707"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_gate_folder_with_no_comparison_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results" / "gates" / "080808").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_tree_with_no_gate_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_accuracy_files_one_case_record_per_case_it_counts_unbound(root)" in text
    assert "bad_gate_accuracy_files_one_case_record_per_case_it_counts" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "counts an accuracy case it files no record for" in text
