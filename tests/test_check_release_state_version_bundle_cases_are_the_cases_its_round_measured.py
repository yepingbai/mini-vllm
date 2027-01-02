"""Tests for the bundle case-set arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _version_bundle_cases_are_the_cases_its_round_measured_unbound as arm,
)

THREE = ("decode_b1", "decode_b8", "prefill_512")


def _write(
    root: Path,
    bundle: str = "v001",
    cases: object = THREE,
    measured: object = THREE,
    manifest: bool = True,
    comparison: bool = True,
    run_id: object = "010101",
) -> None:
    versions = root / "benchmarks" / "results" / "versions" / bundle
    versions.mkdir(parents=True, exist_ok=True)
    gates = root / "benchmarks" / "results" / "gates" / str(run_id)
    gates.mkdir(parents=True, exist_ok=True)
    if manifest:
        payload: dict = {"version": bundle, "run_id": run_id}
        if cases is not None:
            payload["cases"] = (
                {name: {"baseline": 1.0, "candidate": 1.0, "ratio": 1.0} for name in cases}
                if isinstance(cases, tuple)
                else cases
            )
        (versions / "manifest.json").write_text(json.dumps(payload), encoding="utf-8")
    if comparison:
        (gates / "comparison.json").write_text(
            json.dumps(
                {"run_id": run_id, "metrics": {name: {"ratio_tok_s": 1.0} for name in measured}}
                if isinstance(measured, tuple)
                else {"run_id": run_id, "metrics": measured}
            ),
            encoding="utf-8",
        )


def test_no_versions_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_bundle_listing_the_cases_its_gate_measured_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_case_the_gate_never_measured_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, cases=THREE + ("decode_b32",))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "decode_b32" in rows[0]
    assert "never measured" in rows[0]


def test_a_case_the_bundle_drops_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, cases=("decode_b1", "decode_b8"))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "prefill_512" in rows[0]
    assert "drops" in rows[0]


def test_a_swapped_case_is_reported_both_ways(tmp_path: Path) -> None:
    _write(tmp_path, cases=("decode_b1", "decode_b8", "decode_b32"))
    rows = arm(tmp_path)
    assert len(rows) == 2


def test_the_order_of_cases_is_not_a_claim(tmp_path: Path) -> None:
    _write(tmp_path, cases=tuple(reversed(THREE)))
    assert arm(tmp_path) == []


def test_a_round_without_a_comparison_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, comparison=False)
    assert arm(tmp_path) == []


def test_a_bundle_without_cases_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, cases=None)
    assert arm(tmp_path) == []


def test_empty_cases_are_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, cases={})
    assert arm(tmp_path) == []


def test_cases_that_are_not_a_mapping_are_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, cases=["decode_b8"])
    assert arm(tmp_path) == []


def test_a_comparison_without_metrics_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, measured={})
    assert arm(tmp_path) == []


def test_metrics_that_are_not_a_mapping_are_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, measured=["decode_b8"])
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


def test_an_empty_manifest_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v006"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text("{}", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_comparison_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path)
    path = tmp_path / "benchmarks" / "results" / "gates" / "010101" / "comparison.json"
    path.write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_bundle_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, bundle="v001")
    _write(tmp_path, bundle="v002", cases=("decode_b1",), run_id="010102")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v002" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_bundle_cases_are_the_cases_its_round_measured_unbound(root)" in text
    assert "bad_version_bundle_cases_are_the_cases_its_round_measured" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a bundle reports cases its own round did not measure" in text
