"""Tests for the bundle accuracy-line arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _version_bundle_states_the_accuracy_its_round_recorded_unbound as arm,
)


def _write(
    root: Path,
    bundle: str = "v001",
    stated: object = "12/12",
    exact: int = 12,
    total: int = 12,
    passed: object = True,
    manifest: bool = True,
    row: bool = True,
) -> None:
    d = root / "benchmarks" / "results" / "versions" / bundle
    d.mkdir(parents=True, exist_ok=True)
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    run_id = f"01010{bundle[-1]}"
    (ledger / f"{run_id}.json").write_text(
        json.dumps({"run_id": run_id, "accuracy": {"exact": exact, "total": total, "passed": passed}}),
        encoding="utf-8",
    )
    if manifest:
        (d / "manifest.json").write_text(
            json.dumps(
                {
                    "version": bundle,
                    "accuracy": stated,
                    "ledger_entry": f"benchmarks/ledger/{run_id}.json",
                }
            ),
            encoding="utf-8",
        )
    if not row:
        (ledger / f"{run_id}.json").unlink()


def test_no_versions_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_matching_sweep_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_many_matching_sweeps_are_silent(tmp_path: Path) -> None:
    for n in range(1, 4):
        _write(tmp_path, bundle=f"v00{n}")
    assert arm(tmp_path) == []


def test_a_sweep_that_claims_a_perfect_run_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, exact=11, total=12)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "11/12" in rows[0]


def test_a_sweep_that_understates_its_run_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, stated="11/12")
    assert len(arm(tmp_path)) == 1


def test_a_bare_count_without_the_total_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, stated="12")
    assert len(arm(tmp_path)) == 1


def test_a_count_with_a_space_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, stated="12 / 12")
    assert len(arm(tmp_path)) == 1


def test_a_manifest_without_an_accuracy_line_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, stated=None)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "states no accuracy line" in rows[0]


def test_a_numeric_accuracy_is_not_a_line(tmp_path: Path) -> None:
    _write(tmp_path, stated=12)
    assert len(arm(tmp_path)) == 1


def test_a_sweep_its_row_failed_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, passed=False)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "marks the sweep failed" in rows[0]


def test_a_row_without_a_sweep_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path)
    d = tmp_path / "benchmarks" / "results" / "versions" / "v001"
    ledger = tmp_path / "benchmarks" / "ledger" / "010101.json"
    ledger.write_text(json.dumps({"run_id": "010101"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_row_with_a_non_numeric_total_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, total="twelve")
    assert arm(tmp_path) == []


def test_a_row_with_a_boolean_count_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, exact=True, total=True)
    assert arm(tmp_path) == []


def test_a_bundle_without_a_row_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, row=False)
    assert arm(tmp_path) == []


def test_a_bundle_without_a_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, manifest=False)
    assert arm(tmp_path) == []


def test_a_manifest_without_a_citation_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v004"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({"accuracy": "12/12"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_manifest_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v005"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_bundle_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, bundle="v001")
    _write(tmp_path, bundle="v002", exact=10)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v002" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_bundle_states_the_accuracy_its_round_recorded_unbound(root)" in text
    assert "bad_version_bundle_states_the_accuracy_its_round_recorded" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a bundle advertises an accuracy its own row did not count" in text
