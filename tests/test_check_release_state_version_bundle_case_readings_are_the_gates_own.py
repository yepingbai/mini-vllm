"""Tests for the bundle case-reading arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _version_bundle_case_readings_are_the_gates_own_unbound as arm,
)

B1 = 15.5
B8 = 80.25
TTFT = 1150.5


def _cases(
    b1: tuple[float, float] = (B1, B1),
    b8: tuple[float, float] = (B8, B8),
    pre: tuple[float, float] = (TTFT, TTFT),
) -> dict:
    return {
        "decode_b1": {"baseline": b1[0], "candidate": b1[1], "ratio": 1.0},
        "decode_b8": {"baseline": b8[0], "candidate": b8[1], "ratio": 1.0},
        "prefill_512": {"baseline": pre[0], "candidate": pre[1], "ratio": 1.0},
    }


def _metrics(cases: dict) -> dict:
    return {
        name: {
            "baseline": {
                "primary_tok_s": held["baseline"],
                "ttft_p50_ms": held["baseline"],
            },
            "candidate": {
                "primary_tok_s": held["candidate"],
                "ttft_p50_ms": held["candidate"],
            },
        }
        for name, held in cases.items()
    }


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
    real = _metrics(_cases()) if metrics is None else metrics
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


def test_readings_the_gate_recorded_are_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_decode_throughput_from_another_round_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, cases=_cases(b8=(80.25, 99.5)))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "decode_b8" in rows[0]
    assert "candidate" in rows[0]


def test_swapped_sides_are_reported(tmp_path: Path) -> None:
    _write(tmp_path, cases=_cases(b1=(15.5, 14.25)))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "baseline" in rows[0] or "candidate" in rows[0]


def test_a_prefill_number_taken_from_the_wrong_column_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, cases=_cases(pre=(1150.5, 0.86)))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "prefill_512" in rows[0]
    assert "ttft_p50_ms" in rows[0]


def test_a_drift_inside_the_tolerance_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, cases=_cases(b1=(B1, B1 * (1 + 1e-13))))
    assert arm(tmp_path) == []


def test_a_drift_above_the_tolerance_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, cases=_cases(b1=(B1, B1 * 1.0001)))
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


def test_a_reading_that_is_not_a_number_is_out_of_scope(tmp_path: Path) -> None:
    held = _cases()
    held["decode_b8"]["candidate"] = "80.25"
    _write(tmp_path, cases=held)
    assert arm(tmp_path) == []


def test_a_gate_reading_that_is_missing_is_out_of_scope(tmp_path: Path) -> None:
    held = _cases()
    real = _metrics(held)
    del real["decode_b8"]["candidate"]["primary_tok_s"]
    _write(tmp_path, cases=held, metrics=real)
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
    _write(tmp_path, bundle="v002", cases=_cases(b8=(80.25, 70.0)), run_id="010102")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v002" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_bundle_case_readings_are_the_gates_own_unbound(root)" in text
    assert "bad_version_bundle_case_readings_are_the_gates_own" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a bundle states a case reading its own gate did not record" in text
