"""Tests for the bundle ratio arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _version_bundle_ratios_are_the_gates_own_unbound as arm,
)

B1 = 1.0557
B8 = 0.98083
PRE = 1.2837


def _cases(
    b1: float = B1, b8: float = B8, pre: float = PRE
) -> dict:
    return {
        "decode_b1": {"baseline": 15.0, "candidate": 15.5, "ratio": b1},
        "decode_b8": {"baseline": 80.0, "candidate": 79.0, "ratio": b8},
        "prefill_512": {"baseline": 1150.0, "candidate": 900.0, "ratio": pre},
    }


def _metrics(ratios: dict) -> dict:
    return {
        "decode_b1": {"ratio_tok_s": ratios["decode_b1"]},
        "decode_b8": {"ratio_tok_s": ratios["decode_b8"]},
        "prefill_512": {"ratio_ttft_base_over_candidate": ratios["prefill_512"]},
    }


GATE = {"decode_b1": B1, "decode_b8": B8, "prefill_512": PRE}


def _write(
    root: Path,
    bundle: str = "v001",
    cases: object = None,
    metrics: object = None,
    manifest: bool = True,
    comparison: bool = True,
    run_id: object = "010101",
) -> None:
    versions = root / "benchmarks" / "results" / "versions" / bundle
    versions.mkdir(parents=True, exist_ok=True)
    gates = root / "benchmarks" / "results" / "gates" / str(run_id)
    gates.mkdir(parents=True, exist_ok=True)
    held = _cases() if cases is None else cases
    real = _metrics(GATE) if metrics is None else metrics
    if manifest:
        (versions / "manifest.json").write_text(
            json.dumps({"version": bundle, "run_id": run_id, "cases": held}),
            encoding="utf-8",
        )
    if comparison:
        (gates / "comparison.json").write_text(
            json.dumps({"run_id": run_id, "metrics": real}), encoding="utf-8"
        )


def test_no_versions_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_ratios_the_gate_recorded_are_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_decode_ratio_from_another_round_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, cases=_cases(b8=1.1121))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "decode_b8" in rows[0]
    assert "ratio_tok_s" in rows[0]


def test_a_prefill_ratio_taken_from_the_decode_column_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, cases=_cases(pre=0.7790))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "prefill_512" in rows[0]
    assert "ratio_ttft_base_over_candidate" in rows[0]


def test_an_inverted_ratio_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, cases=_cases(b1=1 / B1))
    assert len(arm(tmp_path)) == 1


def test_a_drift_inside_the_tolerance_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, cases=_cases(b1=B1 * (1 + 1e-13)))
    assert arm(tmp_path) == []


def test_a_drift_above_the_tolerance_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, cases=_cases(b1=B1 * 1.0001))
    assert len(arm(tmp_path)) == 1


def test_a_case_the_gate_never_recorded_is_out_of_scope(tmp_path: Path) -> None:
    held = _cases()
    held["decode_b32"] = {"baseline": 1.0, "candidate": 2.0, "ratio": 2.0}
    _write(tmp_path, cases=held)
    assert arm(tmp_path) == []


def test_a_round_without_a_comparison_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, comparison=False)
    assert arm(tmp_path) == []


def test_a_bundle_without_cases_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, cases={})
    assert arm(tmp_path) == []


def test_cases_that_are_not_a_mapping_are_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, cases=["decode_b8"])
    assert arm(tmp_path) == []


def test_a_ratio_that_is_not_a_number_is_out_of_scope(tmp_path: Path) -> None:
    held = _cases()
    held["decode_b8"]["ratio"] = "0.98"
    _write(tmp_path, cases=held)
    assert arm(tmp_path) == []


def test_a_gate_ratio_that_is_missing_is_out_of_scope(tmp_path: Path) -> None:
    real = _metrics(GATE)
    del real["decode_b8"]["ratio_tok_s"]
    _write(tmp_path, metrics=real)
    assert arm(tmp_path) == []


def test_a_null_gate_ratio_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, metrics={"decode_b1": {"ratio_tok_s": None}})
    assert arm(tmp_path) == []


def test_a_bundle_without_a_run_id_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, run_id=None)
    assert arm(tmp_path) == []


def test_a_bundle_without_a_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, manifest=False)
    assert arm(tmp_path) == []


def test_a_manifest_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v005"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_comparison_without_metrics_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, metrics={})
    assert arm(tmp_path) == []


def test_each_bundle_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, bundle="v001")
    _write(tmp_path, bundle="v002", cases=_cases(b8=1.1121), run_id="010102")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v002" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_bundle_ratios_are_the_gates_own_unbound(root)" in text
    assert "bad_version_bundle_ratios_are_the_gates_own" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a bundle states a case ratio its own gate did not record" in text
