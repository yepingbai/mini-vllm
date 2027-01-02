"""Tests for the rounds-balance-the-position arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_rounds_balance_the_position_they_run_in_unbound as arm,
)

DESIGN = [
    {"order": "ABBA", "start_order": "baseline-first"},
    {"order": "ABBA", "start_order": "candidate-first"},
    {"order": "BAAB", "start_order": "baseline-first"},
    {"order": "BAAB", "start_order": "candidate-first"},
]


def _write(root: Path, rounds: object, name: str = "032221") -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "comparison.json").write_text(
        json.dumps({"rounds": rounds}), encoding="utf-8"
    )


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_design_the_archive_runs_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, DESIGN)
    assert arm(tmp_path) == []


def test_a_single_round_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [{"order": "ABBA", "start_order": "baseline-first"}])
    assert arm(tmp_path) == []


def test_a_pair_run_twice_is_reported(tmp_path: Path) -> None:
    _write(
        tmp_path,
        [
            {"order": "ABBA", "start_order": "baseline-first"},
            {"order": "ABBA", "start_order": "baseline-first"},
        ],
    )
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "2 times" in bad[0]
    assert "not at all" in bad[0]


def test_a_repeated_pair_is_reported(tmp_path: Path) -> None:
    _write(
        tmp_path,
        [
            {"order": "ABBA", "start_order": "baseline-first"},
            {"order": "ABBA", "start_order": "baseline-first"},
            {"order": "BAAB", "start_order": "baseline-first"},
            {"order": "BAAB", "start_order": "candidate-first"},
        ],
    )
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert any("first slot favours one side" in line for line in bad)
    assert all("gates/032221/comparison.json" in line for line in bad)


def test_an_unbalanced_order_is_reported(tmp_path: Path) -> None:
    _write(
        tmp_path,
        [
            {"order": "ABBA", "start_order": "baseline-first"},
            {"order": "ABBA", "start_order": "baseline-first"},
            {"order": "BAAB", "start_order": "candidate-first"},
        ],
    )
    bad = arm(tmp_path)
    assert any("first slot favours one side" in line for line in bad)


def test_two_balanced_orders_are_silent(tmp_path: Path) -> None:
    _write(
        tmp_path,
        [
            {"order": "ABBA", "start_order": "baseline-first"},
            {"order": "ABBA", "start_order": "candidate-first"},
            {"order": "ABAB", "start_order": "baseline-first"},
            {"order": "ABAB", "start_order": "candidate-first"},
        ],
    )
    assert arm(tmp_path) == []


def test_a_repeated_design_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, DESIGN + DESIGN)
    bad = arm(tmp_path)
    assert len(bad) == 4
    assert all("not at all" in line for line in bad)


def test_a_round_without_an_order_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [{"start_order": "baseline-first"}, {"round": 1}])
    assert arm(tmp_path) == []


def test_a_round_without_a_start_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [{"order": "ABBA"}, {"order": "ABBA"}])
    assert arm(tmp_path) == []


def test_a_gate_without_rounds_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "032221"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({"kind": "gate"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_rounds_field_that_is_not_a_list_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"order": "ABBA"})
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "032221"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_one_unbalanced_gate_among_good_ones_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, DESIGN, name="032221")
    _write(
        tmp_path,
        [
            {"order": "ABBA", "start_order": "baseline-first"},
            {"order": "ABBA", "start_order": "baseline-first"},
        ],
        name="032222",
    )
    bad = arm(tmp_path)
    assert all("gates/032222/comparison.json" in line for line in bad)


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_rounds_balance_the_position_they_run_in_unbound(root)" in text
    assert "bad_gate_rounds_balance_the_position_they_run_in" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate's rounds do not balance the position they run in" in text
