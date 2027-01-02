"""Tests for the case ratio arithmetic arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_case_ratio_is_the_quotient_beside_it_unbound as arm,
)


def _throughput(before: float, after: float, ratio: object = None) -> dict:
    return {
        "baseline": {"primary_tok_s": before},
        "candidate": {"primary_tok_s": after},
        "ratio_tok_s": (after / before) if ratio is None else ratio,
    }


def _prefill(before: float, after: float, ratio: object = None) -> dict:
    return {
        "baseline": {"ttft_p50_ms": before},
        "candidate": {"ttft_p50_ms": after},
        "ratio_ttft_base_over_candidate": (before / after) if ratio is None else ratio,
    }


def _write(root: Path, metrics: object, name: str = "010101") -> None:
    gate = root / "benchmarks" / "results" / "gates" / name
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "comparison.json").write_text(
        json.dumps({"run_id": name, "metrics": metrics}), encoding="utf-8"
    )


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_throughput_ratio_that_divides_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"decode_b1": _throughput(70.0, 74.0)})
    assert arm(tmp_path) == []


def test_a_prefill_ratio_that_divides_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"prefill_512": _prefill(20.0, 19.0)})
    assert arm(tmp_path) == []


def test_a_throughput_ratio_that_was_inflated_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"decode_b1": _throughput(70.0, 74.0, ratio=1.5)})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010101" in rows[0]
    assert "decode_b1.ratio_tok_s" in rows[0]


def test_a_throughput_ratio_inverted_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"decode_b8": _throughput(240.0, 250.0, ratio=240.0 / 250.0)})
    assert len(arm(tmp_path)) == 1


def test_a_prefill_ratio_inverted_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"prefill_512": _prefill(20.0, 19.0, ratio=19.0 / 20.0)})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "ratio_ttft_base_over_candidate" in rows[0]


def test_a_ratio_off_by_a_rounding_step_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"decode_b1": _throughput(70.0, 74.0, ratio=(74.0 / 70.0) * (1 + 1e-12))})
    assert arm(tmp_path) == []


def test_a_ratio_off_by_a_percent_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"decode_b1": _throughput(70.0, 74.0, ratio=(74.0 / 70.0) * 1.01)})
    assert len(arm(tmp_path)) == 1


def test_a_missing_ratio_is_out_of_scope(tmp_path: Path) -> None:
    block = _throughput(70.0, 74.0)
    del block["ratio_tok_s"]
    _write(tmp_path, {"decode_b1": block})
    assert arm(tmp_path) == []


def test_a_ratio_that_is_not_numeric_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, {"decode_b1": _throughput(70.0, 74.0, ratio="1.057")})
    assert arm(tmp_path) == []


def test_a_boolean_ratio_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, {"decode_b1": _throughput(70.0, 74.0, ratio=True)})
    assert arm(tmp_path) == []


def test_a_missing_reading_is_out_of_scope(tmp_path: Path) -> None:
    block = _throughput(70.0, 74.0, ratio=1.5)
    del block["baseline"]["primary_tok_s"]
    _write(tmp_path, {"decode_b1": block})
    assert arm(tmp_path) == []


def test_a_zero_reading_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, {"decode_b1": _throughput(0.0, 74.0, ratio=1.5)})
    assert arm(tmp_path) == []


def test_a_block_without_readings_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, {"decode_b1": {"ratio_tok_s": 99.0}})
    assert arm(tmp_path) == []


def test_a_case_that_is_not_a_mapping_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, {"decode_b1": 7})
    assert arm(tmp_path) == []


def test_a_gate_without_metrics_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, None)
    assert arm(tmp_path) == []


def test_a_comparison_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "010101"
    gate.mkdir(parents=True)
    (gate / "comparison.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_gate_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, {"decode_b1": _throughput(70.0, 74.0)}, name="010101")
    _write(tmp_path, {"decode_b1": _throughput(70.0, 74.0, ratio=1.5)}, name="010102")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010102" in rows[0]


def test_both_ratios_of_one_case_are_judged(tmp_path: Path) -> None:
    block = _throughput(70.0, 74.0)
    block.update(_prefill(20.0, 19.0, ratio=2.0))
    _write(tmp_path, {"decode_b1": block})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "ratio_ttft_base_over_candidate" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_case_ratio_is_the_quotient_beside_it_unbound(root)" in text
    assert "bad_gate_case_ratio_is_the_quotient_beside_it" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate states a case ratio its own readings do not produce" in text
