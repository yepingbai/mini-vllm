"""Tests for the gate round factor arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_round_factor_is_the_product_of_its_case_ratios_unbound as arm,
)

R1 = 1.0557
R8 = 0.98083
RP = 1.2837
FACTOR = (R1 * R8 * RP) ** (1 / 3)


def _round(
    n: int = 1,
    r1: float = R1,
    r8: float = R8,
    rp: float = RP,
    index: object = None,
) -> dict:
    factor = FACTOR if index is None else index
    return {
        "round": n,
        "order": "ABBA",
        "start_order": "baseline-first",
        "decode_b1": r1,
        "decode_b8": r8,
        "prefill_512": rp,
        "perf_index": factor,
    }


def _write(
    root: Path,
    run: str = "010101",
    rounds: object = None,
) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run
    gates.mkdir(parents=True, exist_ok=True)
    held = [_round(1), _round(2)] if rounds is None else rounds
    (gates / "comparison.json").write_text(
        json.dumps({"run_id": run, "rounds": held}), encoding="utf-8"
    )


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_round_from_its_own_ratios_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_round_factor_no_ratios_multiply_to_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, rounds=[_round(1), _round(2, index=1.052857442754835)])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "round 2" in rows[0]
    assert "010101" in rows[0]


def test_a_factor_rounded_to_three_places_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, rounds=[_round(1, index=round(FACTOR, 3))])
    assert len(arm(tmp_path)) == 1


def test_a_round_below_the_bar_is_still_its_ratios_product(tmp_path: Path) -> None:
    low = (0.99 * 0.99 * 1.05) ** (1 / 3)
    _write(tmp_path, rounds=[_round(1, r1=0.99, r8=0.99, rp=1.05, index=low)])
    assert arm(tmp_path) == []


def test_a_drift_inside_the_tolerance_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, rounds=[_round(1, index=FACTOR * (1 + 1e-13))])
    assert arm(tmp_path) == []


def test_a_drift_above_the_tolerance_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, rounds=[_round(1, index=FACTOR * 1.0001)])
    assert len(arm(tmp_path)) == 1


def test_an_inverted_factor_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, rounds=[_round(1, index=1 / FACTOR)])
    assert len(arm(tmp_path)) == 1


def test_a_round_missing_a_case_ratio_is_out_of_scope(tmp_path: Path) -> None:
    record = _round(1)
    del record["prefill_512"]
    _write(tmp_path, rounds=[record])
    assert arm(tmp_path) == []


def test_a_case_ratio_that_is_not_a_number_is_out_of_scope(tmp_path: Path) -> None:
    record = _round(1)
    record["decode_b8"] = "0.98"
    _write(tmp_path, rounds=[record])
    assert arm(tmp_path) == []


def test_a_case_ratio_that_is_zero_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, rounds=[_round(1, rp=0.0)])
    assert arm(tmp_path) == []


def test_a_case_ratio_that_is_negative_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, rounds=[_round(1, rp=-1.2)])
    assert arm(tmp_path) == []


def test_a_round_factor_that_is_not_a_number_is_out_of_scope(tmp_path: Path) -> None:
    record = _round(1)
    record["perf_index"] = None
    _write(tmp_path, rounds=[record])
    assert arm(tmp_path) == []


def test_a_round_factor_that_is_a_string_is_out_of_scope(tmp_path: Path) -> None:
    record = _round(1)
    record["perf_index"] = "1.0436"
    _write(tmp_path, rounds=[record])
    assert arm(tmp_path) == []


def test_a_gate_without_rounds_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, rounds=[])
    assert arm(tmp_path) == []


def test_rounds_that_are_not_a_list_are_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, rounds={"round": 1})
    assert arm(tmp_path) == []


def test_a_round_that_is_not_a_mapping_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, rounds=[1, 2])
    assert arm(tmp_path) == []


def test_a_comparison_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path)
    (tmp_path / "benchmarks" / "results" / "gates" / "010101"
     / "comparison.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_gate_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, run="010101")
    _write(tmp_path, run="010102", rounds=[_round(1, index=1.17)])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010102" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_round_factor_is_the_product_of_its_case_ratios_unbound(root)" in text
    assert "bad_gate_round_factor_is_the_product_of_its_case_ratios" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate round states a factor its own case ratios do not multiply to" in text
