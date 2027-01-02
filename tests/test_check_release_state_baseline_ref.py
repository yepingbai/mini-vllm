"""Tests for the baseline-ref echo reader in ``check_release_state``.

The arm judged here is
``_row_baseline_ref_is_the_one_its_comparison_names_unbound``: the ref a ledger
row files must be the ref the comparison beside its receipt measured.
"""

import json
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_checker():
    spec = spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


checker = _load_checker()


def _write(root, relative, payload):
    target = Path(root) / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload), encoding="utf-8")
    return target


def _round(root, run="123456", row=None, comparison=None):
    row_payload = row if row is not None else {"baseline": {"ref": "prerelease"}}
    row_payload["gate_artifact"] = f"benchmarks/results/gates/{run}/no_gate.json"
    _write(root, f"benchmarks/ledger/{run}.json", row_payload)
    if comparison is not None:
        _write(root, f"benchmarks/results/gates/{run}/comparison.json", comparison)


def test_agreeing_refs_pass(tmp_path):
    _round(tmp_path, comparison={"baseline": {"ref": "prerelease"}})
    assert checker._row_baseline_ref_is_the_one_its_comparison_names_unbound(tmp_path) == []


def test_differing_refs_are_reported(tmp_path):
    _round(tmp_path, run="140000", comparison={"baseline": {"ref": "672d4b4ff018f067"}})
    assert checker._row_baseline_ref_is_the_one_its_comparison_names_unbound(tmp_path) == [
        "140000: the row files baseline.ref 'prerelease', but the comparison in "
        "140000/ measured '672d4b4ff018f067': the round was filed against a "
        "different line than it measured"
    ]


def test_surrounding_whitespace_is_trimmed(tmp_path):
    _round(tmp_path, row={"baseline": {"ref": " prerelease "}},
           comparison={"baseline": {"ref": "prerelease"}})
    assert checker._row_baseline_ref_is_the_one_its_comparison_names_unbound(tmp_path) == []


def test_report_names_the_row_and_the_directory(tmp_path):
    _round(tmp_path, run="141500", comparison={"baseline": {"ref": "main"}})
    bad = checker._row_baseline_ref_is_the_one_its_comparison_names_unbound(tmp_path)
    assert len(bad) == 1 and "141500" in bad[0] and "141500/" in bad[0]


def test_row_without_ref_is_not_judged(tmp_path):
    _round(tmp_path, row={"baseline": {"sha": "deadbeef"}},
           comparison={"baseline": {"ref": "main"}})
    assert checker._row_baseline_ref_is_the_one_its_comparison_names_unbound(tmp_path) == []


def test_non_string_ref_is_not_judged(tmp_path):
    _round(tmp_path, row={"baseline": {"ref": None}},
           comparison={"baseline": {"ref": "main"}})
    assert checker._row_baseline_ref_is_the_one_its_comparison_names_unbound(tmp_path) == []


def test_comparison_without_ref_is_not_judged(tmp_path):
    _round(tmp_path, comparison={"baseline": {"sha": "deadbeef"}})
    assert checker._row_baseline_ref_is_the_one_its_comparison_names_unbound(tmp_path) == []


def test_missing_comparison_is_not_judged(tmp_path):
    _round(tmp_path, comparison=None)
    assert checker._row_baseline_ref_is_the_one_its_comparison_names_unbound(tmp_path) == []


def test_row_without_baseline_is_not_judged(tmp_path):
    _write(tmp_path, "benchmarks/ledger/123456.json",
           {"gate_artifact": "benchmarks/results/gates/123456/no_gate.json"})
    _write(tmp_path, "benchmarks/results/gates/123456/comparison.json",
           {"baseline": {"ref": "main"}})
    assert checker._row_baseline_ref_is_the_one_its_comparison_names_unbound(tmp_path) == []


def test_directory_falls_back_to_the_row_name(tmp_path):
    _write(tmp_path, "benchmarks/ledger/142500.json", {"baseline": {"ref": "prerelease"}})
    _write(tmp_path, "benchmarks/results/gates/142500/comparison.json",
           {"baseline": {"ref": "main"}})
    bad = checker._row_baseline_ref_is_the_one_its_comparison_names_unbound(tmp_path)
    assert len(bad) == 1 and "142500" in bad[0]


def test_non_mapping_comparison_is_not_judged(tmp_path):
    row = {"baseline": {"ref": "prerelease"},
           "gate_artifact": "benchmarks/results/gates/143500/no_gate.json"}
    _write(tmp_path, "benchmarks/ledger/143500.json", row)
    target = Path(tmp_path) / "benchmarks/results/gates/143500/comparison.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("[1]", encoding="utf-8")
    assert checker._row_baseline_ref_is_the_one_its_comparison_names_unbound(tmp_path) == []


def test_absent_ledger_directory_returns_empty(tmp_path):
    assert checker._row_baseline_ref_is_the_one_its_comparison_names_unbound(tmp_path) == []


def test_the_real_archive_still_passes():
    assert checker._row_baseline_ref_is_the_one_its_comparison_names_unbound(ROOT) == []
