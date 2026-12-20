"""Tests for the per-round gate index arithmetic arm."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _gate_round_index_arithmetic_unbound as arm  # noqa: E402


def _round(b8=1.0, b1=1.0, pre=1.0, index=...):
    record = {"round": 1, "decode_b8": b8, "decode_b1": b1, "prefill_512": pre}
    if index is ...:
        record["perf_index"] = (b8 * b1 * pre) ** (1.0 / 3.0)
    else:
        record["perf_index"] = index
    return record


def _gate(root: Path, run: str, rounds) -> Path:
    gates = root / "benchmarks" / "results" / "gates" / run
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "comparison.json").write_text(
        json.dumps({"run_id": run, "rounds": rounds}), encoding="utf-8"
    )
    return root


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_round_that_states_its_own_cube_root_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "135321", [_round(1.02, 1.05, 0.99)])
    assert arm(tmp_path) == []


def test_several_rounds_are_judged_separately(tmp_path: Path) -> None:
    _gate(tmp_path, "135321", [_round(1.0, 1.0, 1.0), _round(0.9, 1.1, 1.0), _round(1.2, 0.8, 1.0)])
    assert arm(tmp_path) == []


def test_a_file_without_rounds_is_not_judged(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "054005"
    gates.mkdir(parents=True)
    (gates / "comparison.json").write_text(json.dumps({"run_id": "054005"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_round_without_an_index_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "135321", [_round(index=None)])
    assert arm(tmp_path) == []


def test_a_round_without_its_cases_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "135321", [{"round": 1, "perf_index": 1.5}])
    assert arm(tmp_path) == []


def test_a_round_with_a_non_numeric_case_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "135321", [{"round": 1, "perf_index": 1.2,
                                "decode_b8": "fast", "decode_b1": 1.0,
                                "prefill_512": 1.0}])
    assert arm(tmp_path) == []


def test_a_non_positive_product_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "135321", [{"round": 1, "perf_index": -1.0,
                                "decode_b8": -1.0, "decode_b1": 1.0,
                                "prefill_512": 1.0}])
    assert arm(tmp_path) == []


def test_a_non_mapping_round_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "135321", ["round one"])
    assert arm(tmp_path) == []


def test_an_invented_index_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "135321", [_round(1.02, 1.05, 0.99, index=1.2)])
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "135321" in problems[0] and "round 1" in problems[0]


def test_the_median_of_the_wrong_number_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "135321", [_round(0.95, 0.95, 0.95, index=1.03)])
    problems = arm(tmp_path)
    assert len(problems) == 1 and "1.030000" in problems[0]


def test_only_the_wrong_round_is_named(tmp_path: Path) -> None:
    _gate(tmp_path, "135321", [
        _round(1.0, 1.0, 1.0),
        _round(1.0, 1.0, 1.0, index=0.5),
    ])
    problems = arm(tmp_path)
    assert len(problems) == 1 and "round 2" in problems[0]


def test_a_round_off_by_a_thousandth_is_reported(tmp_path: Path) -> None:
    good = (1.0 * 1.0 * 1.0) ** (1.0 / 3.0)
    _gate(tmp_path, "135321", [_round(1.0, 1.0, 1.0, index=good * 1.001)])
    assert len(arm(tmp_path)) == 1


def test_a_round_off_by_a_billionth_is_silent(tmp_path: Path) -> None:
    good = (1.04 * 1.04 * 1.04) ** (1.0 / 3.0)
    _gate(tmp_path, "135321", [_round(1.04, 1.04, 1.04, index=good * (1 + 1e-12))])
    assert arm(tmp_path) == []


def test_the_real_archive_rounds_state_their_own_cube_root(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    if not (root / "benchmarks" / "results" / "gates").is_dir():
        return
    assert arm(root) == []
