"""Tests for the gate factor arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_factor_is_the_product_of_its_own_ratios_unbound as arm,
)

R1 = 1.0557
R8 = 0.98083
RP = 1.2837
FACTOR = (R1 * R8 * RP) ** (1 / 3)


def _metrics(r1: float = R1, r8: float = R8, rp: float = RP) -> dict:
    return {
        "decode_b1": {"ratio_tok_s": r1},
        "decode_b8": {"ratio_tok_s": r8},
        "prefill_512": {"ratio_ttft_base_over_candidate": rp},
    }


def _write(
    root: Path,
    run: str = "010101",
    index: object = FACTOR,
    metrics: object = None,
) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run
    gates.mkdir(parents=True, exist_ok=True)
    real = _metrics() if metrics is None else metrics
    (gates / "comparison.json").write_text(
        json.dumps({"run_id": run, "perf_index": index, "metrics": real}),
        encoding="utf-8",
    )


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_factor_from_its_own_ratios_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_headline_no_samples_multiply_to_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, index=1.1659242746272722)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "perf_index" in rows[0]
    assert "010101" in rows[0]


def test_a_factor_rounded_to_three_places_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, index=round(FACTOR, 3))
    assert len(arm(tmp_path)) == 1


def test_a_factor_below_one_is_still_the_ratios_product(tmp_path: Path) -> None:
    low = (0.99 * 0.99 * 0.99) ** (1 / 3)
    _write(tmp_path, index=low, metrics=_metrics(0.99, 0.99, 0.99))
    assert arm(tmp_path) == []


def test_a_drift_inside_the_tolerance_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, index=FACTOR * (1 + 1e-13))
    assert arm(tmp_path) == []


def test_a_drift_above_the_tolerance_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, index=FACTOR * 1.0001)
    assert len(arm(tmp_path)) == 1


def test_an_inverted_factor_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, index=1 / FACTOR)
    assert len(arm(tmp_path)) == 1


def test_a_missing_case_ratio_is_out_of_scope(tmp_path: Path) -> None:
    real = _metrics()
    del real["prefill_512"]["ratio_ttft_base_over_candidate"]
    _write(tmp_path, metrics=real)
    assert arm(tmp_path) == []


def test_a_ratio_that_is_not_a_number_is_out_of_scope(tmp_path: Path) -> None:
    real = _metrics()
    real["decode_b8"]["ratio_tok_s"] = "0.98"
    _write(tmp_path, metrics=real)
    assert arm(tmp_path) == []


def test_a_ratio_that_is_zero_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, metrics=_metrics(rp=0.0))
    assert arm(tmp_path) == []


def test_a_ratio_that_is_negative_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, metrics=_metrics(rp=-1.2))
    assert arm(tmp_path) == []


def test_a_factor_that_is_not_a_number_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, index=None)
    assert arm(tmp_path) == []


def test_a_factor_that_is_a_string_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, index="1.0436")
    assert arm(tmp_path) == []


def test_a_gate_without_metrics_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, metrics={})
    assert arm(tmp_path) == []


def test_a_comparison_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path)
    (tmp_path / "benchmarks" / "results" / "gates" / "010101"
     / "comparison.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_comparison_that_is_not_a_mapping_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path)
    (tmp_path / "benchmarks" / "results" / "gates" / "010101"
     / "comparison.json").write_text(json.dumps([1, 2]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_gate_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, run="010101")
    _write(tmp_path, run="010102", index=1.17)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010102" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_factor_is_the_product_of_its_own_ratios_unbound(root)" in text
    assert "bad_gate_factor_is_the_product_of_its_own_ratios" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate states a factor its own case ratios do not multiply to" in text
