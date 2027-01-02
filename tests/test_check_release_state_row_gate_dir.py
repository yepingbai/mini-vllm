"""Tests for the changed_files gate-directory ownership arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _row_changed_files_gate_dir_unbound as arm  # noqa: E402


def _row(root: Path, name: str, payload) -> Path:
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{name}.json").write_text(json.dumps(payload), encoding="utf-8")
    return root


def test_no_ledger_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_row_without_changed_files_is_not_judged(tmp_path: Path) -> None:
    _row(tmp_path, "123553", {"run_id": "123553"})
    assert arm(tmp_path) == []


def test_own_gate_directory_is_silent(tmp_path: Path) -> None:
    _row(tmp_path, "123553", {"run_id": "123553",
                              "changed_files": ["benchmarks/results/gates/123553/no_gate.json"]})
    assert arm(tmp_path) == []


def test_another_rounds_gate_directory_is_reported(tmp_path: Path) -> None:
    _row(tmp_path, "123553", {"run_id": "123553",
                              "changed_files": ["benchmarks/results/gates/121551/no_gate.json"]})
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "123553" in problems[0] and "gates/121551/..." in problems[0]


def test_a_directory_that_is_not_a_round_is_not_judged(tmp_path: Path) -> None:
    _row(tmp_path, "122003", {"run_id": "122003",
                              "changed_files": ["benchmarks/results/gates/aa_calibration/summary.json"]})
    assert arm(tmp_path) == []


def test_a_named_directory_with_its_own_ledger_row_is_judged(tmp_path: Path) -> None:
    _row(tmp_path, "revive_215701", {"run_id": "revive_215701"})
    _row(tmp_path, "123553", {"run_id": "123553",
                              "changed_files": ["benchmarks/results/gates/revive_215701/gate.json"]})
    assert len(arm(tmp_path)) == 1


def test_a_row_naming_its_own_run_twice_is_silent(tmp_path: Path) -> None:
    _row(tmp_path, "123553", {"run_id": "123553", "changed_files": [
        "benchmarks/results/gates/123553/a.json",
        "benchmarks/results/gates/123553/b.json",
    ]})
    assert arm(tmp_path) == []


def test_the_foreign_directories_are_deduplicated(tmp_path: Path) -> None:
    _row(tmp_path, "123553", {"run_id": "123553", "changed_files": [
        "benchmarks/results/gates/121551/a.json",
        "benchmarks/results/gates/121551/b.json",
    ]})
    problems = arm(tmp_path)
    assert len(problems) == 1 and problems[0].count("gates/121551/...") == 1


def test_a_path_outside_the_gates_tree_is_not_judged(tmp_path: Path) -> None:
    _row(tmp_path, "123553", {"run_id": "123553", "changed_files": ["benchmarks/ledger/123553.json"]})
    assert arm(tmp_path) == []


def test_the_run_id_falls_back_to_the_file_name(tmp_path: Path) -> None:
    _row(tmp_path, "123553", {"changed_files": ["benchmarks/results/gates/123553/no_gate.json"]})
    assert arm(tmp_path) == []


def test_a_row_with_a_non_list_changed_files_is_not_judged(tmp_path: Path) -> None:
    _row(tmp_path, "123553", {"run_id": "123553", "changed_files": "benchmarks/ledger/123553.json"})
    assert arm(tmp_path) == []


def test_a_non_string_entry_is_not_judged(tmp_path: Path) -> None:
    _row(tmp_path, "123553", {"run_id": "123553", "changed_files": [None, 7]})
    assert arm(tmp_path) == []


def test_two_rows_are_each_reported(tmp_path: Path) -> None:
    _row(tmp_path, "123553", {"run_id": "123553",
                              "changed_files": ["benchmarks/results/gates/121551/a.json"]})
    _row(tmp_path, "123554", {"run_id": "123554",
                              "changed_files": ["benchmarks/results/gates/121551/a.json"]})
    assert len(arm(tmp_path)) == 2


def test_the_real_ledger_owns_every_gate_directory_it_names() -> None:
    root = Path(__file__).resolve().parents[1]
    assert arm(root) == []
