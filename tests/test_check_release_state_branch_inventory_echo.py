"""Tests for the arm that holds an inventory's quoted row to the ledger row."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_branch_inventory_echo_is_the_ledger_row_it_quotes_unbound"


def _module():
    spec = importlib.util.spec_from_file_location(
        "release_state_under_test", ROOT / "scripts" / "check_release_state.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def arm():
    return getattr(_module(), ARM)


def _archive(tmp_path: Path, quote: dict, row: dict | None = None,
             run: str = "222222") -> Path:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "111111"
    gates.mkdir(parents=True, exist_ok=True)
    body = {"run_id": "111111", "branches": [{"name": "b1", "ledger": dict(quote)}]}
    (gates / "branch_inventory.json").write_text(json.dumps(body), encoding="utf-8")
    if row is not None:
        ledgers = tmp_path / "benchmarks" / "ledger"
        ledgers.mkdir(parents=True, exist_ok=True)
        (ledgers / f"{run}.json").write_text(json.dumps(row), encoding="utf-8")
    return tmp_path


ROW = {"run_id": "222222", "decision": "rejected", "kind": "no_gate",
       "branch": "bench-dev-improved-222222-agent1", "proposal_id": "222222-p1",
       "gate_artifact": "benchmarks/results/gates/222222/no_gate.json",
       "perf_index": None}


def test_a_quote_equal_to_the_row_is_silent(arm, tmp_path):
    assert arm(_archive(tmp_path, ROW, ROW)) == []


def test_a_quote_with_a_different_decision_breaks(arm, tmp_path):
    quote = dict(ROW, decision="accepted")
    assert len(arm(_archive(tmp_path, quote, ROW))) == 1


def test_a_quote_with_a_different_gate_artifact_breaks(arm, tmp_path):
    quote = dict(ROW, gate_artifact="benchmarks/results/gates/222222/gate.json")
    assert len(arm(_archive(tmp_path, quote, ROW))) == 1


def test_a_quote_with_a_different_perf_index_breaks(arm, tmp_path):
    quote = dict(ROW, perf_index=1.04)
    assert len(arm(_archive(tmp_path, quote, ROW))) == 1


def test_a_quote_with_a_different_branch_breaks(arm, tmp_path):
    quote = dict(ROW, branch="prerelease")
    assert len(arm(_archive(tmp_path, quote, ROW))) == 1


def test_the_break_names_the_run(arm, tmp_path):
    quote = dict(ROW, decision="accepted")
    assert "222222" in arm(_archive(tmp_path, quote, ROW))[0]


def test_the_break_names_the_field(arm, tmp_path):
    quote = dict(ROW, decision="accepted")
    assert "decision" in arm(_archive(tmp_path, quote, ROW))[0]


def test_the_break_states_both_values(arm, tmp_path):
    quote = dict(ROW, decision="accepted")
    message = arm(_archive(tmp_path, quote, ROW))[0]
    assert "'accepted'" in message and "'rejected'" in message


def test_every_quoted_field_is_compared(arm, tmp_path):
    quote = dict(ROW, decision="accepted", kind="gate", branch="prerelease")
    assert len(arm(_archive(tmp_path, quote, ROW))) == 3


def test_a_field_the_row_never_states_is_skipped(arm, tmp_path):
    quote = dict(ROW, decision="accepted")
    row = {k: v for k, v in ROW.items() if k != "decision"}
    assert arm(_archive(tmp_path, quote, row)) == []


def test_a_field_the_quote_never_writes_is_skipped(arm, tmp_path):
    quote = {"run_id": "222222", "kind": "no_gate"}
    assert arm(_archive(tmp_path, quote, ROW)) == []


def test_a_quote_without_a_run_id_is_skipped(arm, tmp_path):
    quote = {"decision": "accepted"}
    assert arm(_archive(tmp_path, quote, ROW)) == []


def test_a_row_not_on_disk_is_skipped(arm, tmp_path):
    quote = dict(ROW, decision="accepted")
    assert arm(_archive(tmp_path, quote, None)) == []


def test_an_entry_without_a_quote_is_skipped(arm, tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "111111"
    gates.mkdir(parents=True)
    body = {"branches": [{"name": "b1"}]}
    (gates / "branch_inventory.json").write_text(json.dumps(body), encoding="utf-8")
    assert arm(tmp_path) == []


def test_another_gate_file_is_not_read(arm, tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "111111"
    gates.mkdir(parents=True)
    body = {"branches": [{"name": "b1", "ledger": dict(ROW, decision="accepted")}]}
    (gates / "branch_triage.json").write_text(json.dumps(body), encoding="utf-8")
    ledgers = tmp_path / "benchmarks" / "ledger"
    ledgers.mkdir(parents=True)
    (ledgers / "222222.json").write_text(json.dumps(ROW), encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_archive_agrees_with_itself(arm):
    assert arm(ROOT) == []


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_branch_inventory_echo_is_the_ledger_row_it_quotes = "
        "_branch_inventory_echo_is_the_ledger_row_it_quotes_unbound(root)\n"
    ) in source
    assert "a branch inventory quotes a ledger row it does not match: " in source
    assert arm(_archive(tmp_path, ROW, ROW)) == []
