"""A row that was not merged must leave the merge clause false."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_unmerged_row_does_not_claim_the_merge_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


def _row(root: Path, run: str, decision, merge) -> Path:
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    body = {"run_id": run, "decision": decision, "gates": {"G0_scope": True, "G6_merge": merge}}
    (ledger / f"{run}.json").write_text(json.dumps(body), encoding="utf-8")
    return root


def test_a_rejected_row_that_did_not_merge_is_green(checked, tmp_path):
    _row(tmp_path, "180923", "rejected", False)
    assert checked._unmerged_row_does_not_claim_the_merge_unbound(tmp_path) == []


def test_a_rejected_row_that_claims_the_merge_is_reported(checked, tmp_path):
    _row(tmp_path, "180923", "rejected", True)
    findings = checked._unmerged_row_does_not_claim_the_merge_unbound(tmp_path)
    assert len(findings) == 1
    assert "180923" in findings[0] and "G6_merge" in findings[0]


def test_a_timed_out_row_that_claims_the_merge_is_reported(checked, tmp_path):
    _row(tmp_path, "180923", "timeout", True)
    assert len(checked._unmerged_row_does_not_claim_the_merge_unbound(tmp_path)) == 1


def test_a_timed_out_row_that_did_not_merge_is_green(checked, tmp_path):
    _row(tmp_path, "180923", "timeout", False)
    assert checked._unmerged_row_does_not_claim_the_merge_unbound(tmp_path) == []


def test_a_null_clause_is_not_a_claim(checked, tmp_path):
    _row(tmp_path, "180923", "rejected", None)
    assert checked._unmerged_row_does_not_claim_the_merge_unbound(tmp_path) == []


def test_an_accepted_row_is_not_judged(checked, tmp_path):
    _row(tmp_path, "180923", "accepted", True)
    assert checked._unmerged_row_does_not_claim_the_merge_unbound(tmp_path) == []


def test_a_row_without_the_clause_is_not_judged(checked, tmp_path):
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "180923.json").write_text(
        json.dumps({"decision": "rejected", "gates": {"G0_scope": True}}), encoding="utf-8"
    )
    assert checked._unmerged_row_does_not_claim_the_merge_unbound(tmp_path) == []


def test_a_row_without_a_gates_block_is_not_judged(checked, tmp_path):
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "180923.json").write_text(json.dumps({"decision": "rejected"}), encoding="utf-8")
    assert checked._unmerged_row_does_not_claim_the_merge_unbound(tmp_path) == []


def test_a_string_clause_is_reported(checked, tmp_path):
    _row(tmp_path, "180923", "rejected", "true")
    assert len(checked._unmerged_row_does_not_claim_the_merge_unbound(tmp_path)) == 1


def test_two_rows_are_judged_on_their_own(checked, tmp_path):
    _row(tmp_path, "180923", "rejected", False)
    _row(tmp_path, "181000", "rejected", True)
    findings = checked._unmerged_row_does_not_claim_the_merge_unbound(tmp_path)
    assert len(findings) == 1 and "181000" in findings[0]


def test_a_row_that_will_not_parse_is_not_judged(checked, tmp_path):
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "180923.json").write_text("{not json", encoding="utf-8")
    assert checked._unmerged_row_does_not_claim_the_merge_unbound(tmp_path) == []


def test_a_root_without_a_ledger_is_green(checked, tmp_path):
    assert checked._unmerged_row_does_not_claim_the_merge_unbound(tmp_path) == []


def test_the_real_archive_still_passes(checked):
    assert checked._unmerged_row_does_not_claim_the_merge_unbound(ROOT) == []
