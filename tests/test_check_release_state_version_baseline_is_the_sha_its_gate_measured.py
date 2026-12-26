"""Tests for the bundle baseline sha arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _version_baseline_is_the_sha_its_gate_measured_unbound as arm,
)

FULL = "738679e5314df0343770041a66e13c1bfb95cfe6"
SHORT = FULL[:8]


def _write(
    root: Path,
    bundle: str = "v001",
    stated: object = SHORT,
    measured: object = FULL,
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
            json.dumps({"version": bundle, "run_id": run_id, "baseline_sha": stated}),
            encoding="utf-8",
        )
    if comparison:
        (gates / "comparison.json").write_text(
            json.dumps({"run_id": run_id, "baseline": {"sha": measured}}),
            encoding="utf-8",
        )


def test_no_versions_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_baseline_the_gate_measured_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_full_sha_on_both_sides_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, stated=FULL, measured=FULL)
    assert arm(tmp_path) == []


def test_a_baseline_from_another_round_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, stated="0123456789abcdef")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "baseline" in rows[0]
    assert "v001" in rows[0]


def test_a_sha_of_the_candidate_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, stated="324e09d6")
    assert len(arm(tmp_path)) == 1


def test_a_prefix_that_does_not_match_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, stated=FULL[:-1] + "0")
    assert len(arm(tmp_path)) == 1


def test_a_round_without_a_comparison_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, comparison=False)
    assert arm(tmp_path) == []


def test_a_bundle_without_a_run_id_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, run_id=None)
    assert arm(tmp_path) == []


def test_a_bundle_without_a_baseline_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, stated=None)
    assert arm(tmp_path) == []


def test_a_baseline_that_is_not_a_string_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, stated=738679)
    assert arm(tmp_path) == []


def test_a_gate_without_a_baseline_block_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path)
    gates = tmp_path / "benchmarks" / "results" / "gates" / "010101"
    (gates / "comparison.json").write_text(
        json.dumps({"run_id": "010101", "baseline": None}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_gate_baseline_that_is_not_a_string_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, measured=738679)
    assert arm(tmp_path) == []


def test_a_bundle_without_a_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, manifest=False)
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


def test_a_comparison_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path)
    gates = tmp_path / "benchmarks" / "results" / "gates" / "010101"
    (gates / "comparison.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_bundle_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, bundle="v001")
    _write(tmp_path, bundle="v002", stated="0123456789abcdef", run_id="010102")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v002" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_baseline_is_the_sha_its_gate_measured_unbound(root)" in text
    assert "bad_version_baseline_is_the_sha_its_gate_measured" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a bundle states a baseline its own gate did not measure against" in text
