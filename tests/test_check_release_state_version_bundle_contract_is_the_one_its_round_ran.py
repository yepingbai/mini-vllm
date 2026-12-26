"""Tests for the bundle contract arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _version_bundle_contract_is_the_one_its_round_ran_unbound as arm,
)

CONTRACT = {"model": "Qwen3-0.6B", "dtype": "float32", "device": "cpu", "threads": 8}


def _write(
    root: Path,
    bundle: str = "v001",
    contract: object = CONTRACT,
    gate: object = 1.03,
    config: object = None,
    manifest: bool = True,
    row: bool = True,
) -> None:
    d = root / "benchmarks" / "results" / "versions" / bundle
    d.mkdir(parents=True, exist_ok=True)
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    run_id = f"01010{bundle[-1]}"
    if row:
        (ledger / f"{run_id}.json").write_text(
            json.dumps({"run_id": run_id, "config": config}), encoding="utf-8"
        )
    if manifest:
        (d / "manifest.json").write_text(
            json.dumps(
                {
                    "version": bundle,
                    "contract": contract,
                    "gate": gate,
                    "ledger_entry": f"benchmarks/ledger/{run_id}.json",
                }
            ),
            encoding="utf-8",
        )


def test_no_versions_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_one_contract_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_the_same_contract_across_bundles_is_silent(tmp_path: Path) -> None:
    for n in range(1, 4):
        _write(tmp_path, bundle=f"v00{n}")
    assert arm(tmp_path) == []


def test_a_contract_on_another_thread_count_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, bundle="v001")
    _write(tmp_path, bundle="v002", contract={**CONTRACT, "threads": 16})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v002" in rows[0]


def test_a_contract_on_another_dtype_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, bundle="v001")
    _write(tmp_path, bundle="v002", contract={**CONTRACT, "dtype": "bfloat16"})
    assert len(arm(tmp_path)) == 1


def test_a_manifest_without_a_contract_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, contract=None)
    assert arm(tmp_path) == []


def test_a_contract_missing_a_field_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, contract={"model": "Qwen3-0.6B", "dtype": "float32", "device": "cpu"})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "threads" in rows[0]


def test_an_empty_field_is_not_a_field(tmp_path: Path) -> None:
    _write(tmp_path, contract={**CONTRACT, "model": ""})
    assert len(arm(tmp_path)) == 1


def test_a_contract_that_is_a_string_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, contract="fp32 on cpu")
    assert len(arm(tmp_path)) == 1


def test_a_row_that_ran_other_threads_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, config={"threads": 16, "min_perf_index": 1.03})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "threads" in rows[0]


def test_a_row_run_against_another_bar_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, config={"threads": 8, "min_perf_index": 1.05})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "bar" in rows[0]


def test_an_agreeing_config_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, config={"threads": 8, "min_perf_index": 1.03})
    assert arm(tmp_path) == []


def test_a_row_without_a_config_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, config=None)
    assert arm(tmp_path) == []


def test_a_config_that_is_not_a_mapping_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, config=[8, 1.03])
    assert arm(tmp_path) == []


def test_a_boolean_thread_count_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, config={"threads": True, "min_perf_index": 1.03})
    assert arm(tmp_path) == []


def test_a_bundle_without_a_row_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, row=False)
    assert arm(tmp_path) == []


def test_a_bundle_without_a_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, manifest=False)
    assert arm(tmp_path) == []


def test_a_manifest_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v005"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_bundle_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, bundle="v001")
    _write(tmp_path, bundle="v002", config={"threads": 4})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v002" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_bundle_contract_is_the_one_its_round_ran_unbound(root)" in text
    assert "bad_version_bundle_contract_is_the_one_its_round_ran" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a bundle measures under a contract its own round did not run" in text
