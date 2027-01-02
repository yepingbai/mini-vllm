"""Tests for the gate round count arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_round_count_is_its_own_round_records_unbound as arm,
)


def _rounds(numbers: list[object]) -> list[dict[str, object]]:
    return [{"round": n, "perf_index": 1.0} for n in numbers]


def _write(
    root: Path,
    name: str = "010101",
    declared: object = 4,
    rounds: object = None,
    comparison: bool = True,
) -> None:
    gates = root / "benchmarks" / "results" / "gates" / name
    gates.mkdir(parents=True, exist_ok=True)
    if not comparison:
        return
    if rounds is None:
        rounds = _rounds([1, 2, 3, 4])
    doc = {"run_id": name, "config": {"rounds": declared}, "rounds": rounds}
    (gates / "comparison.json").write_text(json.dumps(doc), encoding="utf-8")


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_four_declared_four_archived_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_two_declared_two_archived_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, declared=2, rounds=_rounds([1, 2]))
    assert arm(tmp_path) == []


def test_four_declared_two_archived_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, rounds=_rounds([1, 2]))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010101" in rows[0]
    assert "4" in rows[0] and "2" in rows[0]


def test_four_declared_five_archived_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, declared=4, rounds=_rounds([1, 2, 3, 4, 5]))
    assert len(arm(tmp_path)) == 1


def test_a_gap_in_the_numbering_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, rounds=_rounds([1, 2, 4]))
    assert len(arm(tmp_path)) == 1


def test_rounds_numbered_from_zero_are_reported(tmp_path: Path) -> None:
    _write(tmp_path, rounds=_rounds([0, 1, 2, 3]))
    assert len(arm(tmp_path)) == 1


def test_rounds_out_of_order_are_reported(tmp_path: Path) -> None:
    _write(tmp_path, rounds=_rounds([2, 1, 3, 4]))
    assert len(arm(tmp_path)) == 1


def test_a_repeated_round_number_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, rounds=_rounds([1, 1, 3, 4]))
    assert len(arm(tmp_path)) == 1


def test_a_gate_without_a_declared_count_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, declared=None)
    assert arm(tmp_path) == []


def test_a_declared_count_that_is_not_a_number_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, declared="4")
    assert arm(tmp_path) == []


def test_a_declared_count_that_is_a_boolean_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, declared=True)
    assert arm(tmp_path) == []


def test_a_gate_without_a_config_block_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path)
    gates = tmp_path / "benchmarks" / "results" / "gates" / "010101"
    (gates / "comparison.json").write_text(
        json.dumps({"rounds": _rounds([1, 2])}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_gate_without_rounds_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, rounds=[])
    assert arm(tmp_path) == []


def test_a_gate_whose_rounds_are_not_a_list_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, rounds={"round": 1})
    assert arm(tmp_path) == []


def test_a_round_record_that_is_not_a_mapping_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, rounds=[1, 2, 3, 4])
    assert arm(tmp_path) == []


def test_a_round_number_that_is_not_an_integer_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, rounds=_rounds([1, 2, "3", 4]))
    assert arm(tmp_path) == []


def test_a_comparison_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "010101"
    gates.mkdir(parents=True)
    (gates / "comparison.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_gate_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, name="010101")
    _write(tmp_path, name="010102", rounds=_rounds([1, 2]))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010102" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_round_count_is_its_own_round_records_unbound(root)" in text
    assert "bad_gate_round_count_is_its_own_round_records" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate archives a different number of rounds than it declares" in text
