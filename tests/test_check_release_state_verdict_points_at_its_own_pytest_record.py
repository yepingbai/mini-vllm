"""Tests for the verdict-to-pytest pointer arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _verdict_pytest_pointer_is_the_record_beside_it_unbound as arm,
)


def _write(root: Path, artifact: object, name: str = "010101",
           verdict: str = "no_gate.json", sibling: bool = True) -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / verdict).write_text(
        json.dumps({"run_id": name, "test_suite": {"artifact": artifact}}),
        encoding="utf-8",
    )
    if sibling:
        (folder / "pytest.json").write_text(json.dumps({"passed": 1}),
                                            encoding="utf-8")


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_full_path_to_the_sibling_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "benchmarks/results/gates/010101/pytest.json")
    assert arm(tmp_path) == []


def test_the_gates_relative_form_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "gates/010101/pytest.json")
    assert arm(tmp_path) == []


def test_the_bare_filename_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "pytest.json")
    assert arm(tmp_path) == []


def test_a_dot_prefix_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "./pytest.json")
    assert arm(tmp_path) == []


def test_a_lookalike_prefix_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "benchmarks/results/gates/010101//./pytest.json")
    assert arm(tmp_path) == []


def test_another_rounds_record_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "benchmarks/results/gates/020202/pytest.json")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "020202" in rows[0]
    assert "010101" in rows[0]


def test_a_path_outside_the_archive_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "/tmp/pytest.log")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "not the record beside it" in rows[0]


def test_a_sibling_that_is_not_held_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "pytest.json", sibling=False)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "does not hold" in rows[0]


def test_a_gate_verdict_is_read_the_same_way(tmp_path: Path) -> None:
    _write(tmp_path, "benchmarks/results/gates/020202/pytest.json",
           verdict="gate.json")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gate.json" in rows[0]


def test_a_verdict_without_a_suite_block_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "010101"
    folder.mkdir(parents=True)
    (folder / "no_gate.json").write_text(json.dumps({"run_id": "010101"}),
                                         encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_empty_pointer_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "   ")
    assert arm(tmp_path) == []


def test_a_pointer_that_is_not_a_string_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, ["pytest.json"])
    assert arm(tmp_path) == []


def test_a_verdict_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, ["x"], verdict="no_gate.json")
    folder = tmp_path / "benchmarks" / "results" / "gates" / "010101"
    (folder / "no_gate.json").write_text(json.dumps([1, 2]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_verdict_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, "benchmarks/results/gates/010101/pytest.json")
    _write(tmp_path, "benchmarks/results/gates/099999/pytest.json",
           name="010102")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010102" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_verdict_pytest_pointer_is_the_record_beside_it_unbound(root)" in text
    assert "bad_verdict_pytest_pointer_is_the_record_beside_it" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "points at pytest evidence that is not the record beside it" in text
