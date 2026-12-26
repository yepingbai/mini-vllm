"""Tests for the bundle factor arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _version_bundle_factor_is_the_gates_own_unbound as arm,
)

FACTOR = 1.043554161820279


def _write(
    root: Path,
    bundle: str = "v001",
    stated: object = FACTOR,
    measured: object = FACTOR,
    manifest: bool = True,
    comparison: bool = True,
    run_id: object = "010101",
) -> None:
    versions = root / "benchmarks" / "results" / "versions" / bundle
    versions.mkdir(parents=True, exist_ok=True)
    gates = root / "benchmarks" / "results" / "gates" / str(run_id)
    gates.mkdir(parents=True, exist_ok=True)
    if manifest:
        (versions / "manifest.json").write_text(
            json.dumps(
                {"version": bundle, "run_id": run_id, "perf_index": stated}
            ),
            encoding="utf-8",
        )
    if comparison:
        (gates / "comparison.json").write_text(
            json.dumps({"run_id": run_id, "perf_index": measured}),
            encoding="utf-8",
        )


def test_no_versions_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_factor_the_gate_computed_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_factor_from_another_round_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, stated=1.1659242746272722)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "perf_index" in rows[0]
    assert "1.1659242746272722" in rows[0]


def test_a_factor_rounded_to_three_places_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, stated=round(FACTOR, 3))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "1.044" in rows[0]


def test_a_factor_below_the_bar_is_still_the_gates_number(tmp_path: Path) -> None:
    _write(tmp_path, stated=1.01, measured=1.01)
    assert arm(tmp_path) == []


def test_a_drift_inside_the_tolerance_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, stated=FACTOR * (1 + 1e-13))
    assert arm(tmp_path) == []


def test_a_drift_above_the_tolerance_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, stated=FACTOR * 1.0001)
    assert len(arm(tmp_path)) == 1


def test_an_inverted_factor_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, stated=1 / FACTOR)
    assert len(arm(tmp_path)) == 1


def test_a_round_without_a_comparison_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, comparison=False)
    assert arm(tmp_path) == []


def test_a_bundle_without_a_run_id_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, run_id=None)
    assert arm(tmp_path) == []


def test_a_bundle_without_a_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, manifest=False)
    assert arm(tmp_path) == []


def test_a_stated_factor_that_is_not_a_number_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, stated="1.0436")
    assert arm(tmp_path) == []


def test_a_stated_factor_that_is_missing_is_out_of_scope(tmp_path: Path) -> None:
    versions = tmp_path / "benchmarks" / "results" / "versions" / "v001"
    versions.mkdir(parents=True)
    (versions / "manifest.json").write_text(
        json.dumps({"version": "v001", "run_id": "010101"}), encoding="utf-8"
    )
    gates = tmp_path / "benchmarks" / "results" / "gates" / "010101"
    gates.mkdir(parents=True)
    (gates / "comparison.json").write_text(
        json.dumps({"run_id": "010101", "perf_index": FACTOR}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_measured_factor_that_is_not_a_number_is_out_of_scope(
    tmp_path: Path,
) -> None:
    _write(tmp_path, measured=None)
    assert arm(tmp_path) == []


def test_a_measured_factor_that_is_a_string_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, measured="1.0436")
    assert arm(tmp_path) == []


def test_a_comparison_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path)
    gates = tmp_path / "benchmarks" / "results" / "gates" / "010101"
    (gates / "comparison.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_manifest_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v005"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_manifest_that_is_not_a_mapping_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v005"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps([1, 2]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_bundle_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, bundle="v001")
    _write(tmp_path, bundle="v002", stated=1.17, run_id="010102")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v002" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_bundle_factor_is_the_gates_own_unbound(root)" in text
    assert "bad_version_bundle_factor_is_the_gates_own" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a bundle states a factor its own gate did not compute" in text
