"""Tests for the arm that makes a receipt file the proposals its round wrote."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_receipt_files_the_proposals_the_round_wrote_unbound"
IDS = ["111111-p1", "111111-p2", "111111-p3"]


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


def _tree(tmp_path: Path, run: str = "111111", filed=None, ids=None,
          receipt=True, proposals=True) -> Path:
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    if proposals:
        (gate / "proposals.json").write_text(
            json.dumps({"proposals": [{"id": i} for i in (IDS if ids is None else ids)]}),
            encoding="utf-8")
    if receipt:
        (gate / "no_gate.json").write_text(
            json.dumps({"run_id": run,
                        "proposals": {"filed": list(IDS if filed is None else filed)}}),
            encoding="utf-8")
    return tmp_path


def test_the_same_ids_are_silent(arm, tmp_path):
    assert arm(_tree(tmp_path)) == []


def test_a_reordered_receipt_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, filed=list(reversed(IDS)))) == []


def test_a_single_proposal_round_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, filed=["111111-p1"], ids=["111111-p1"])) == []


def test_a_dropped_id_breaks(arm, tmp_path):
    assert len(arm(_tree(tmp_path, filed=IDS[:2]))) == 1


def test_the_break_names_the_run(arm, tmp_path):
    assert "111111" in arm(_tree(tmp_path, filed=IDS[:2]))[0]


def test_the_break_names_the_unregistered_id(arm, tmp_path):
    assert "'111111-p3'" in arm(_tree(tmp_path, filed=IDS[:2]))[0]


def test_an_invented_id_breaks(arm, tmp_path):
    assert "'111111-p9'" in arm(_tree(tmp_path, filed=IDS + ["111111-p9"]))[0]


def test_a_round_without_a_receipt_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, receipt=False)) == []


def test_a_receipt_without_a_proposals_block_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, receipt=False)
    gate = root / "benchmarks" / "results" / "gates" / "111111"
    (gate / "no_gate.json").write_text(json.dumps({"run_id": "111111"}), encoding="utf-8")
    assert arm(root) == []


def test_an_empty_filing_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, filed=[])) == []


def test_a_filing_of_non_strings_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, filed=[1, 2, 3])) == []


def test_a_round_without_proposals_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, proposals=False)) == []


def test_an_empty_proposal_list_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, ids=[])) == []


def test_a_proposal_without_an_id_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, proposals=False)
    gate = root / "benchmarks" / "results" / "gates" / "111111"
    (gate / "proposals.json").write_text(json.dumps({"proposals": [{"id": "a"}, {"x": 1}]}), encoding="utf-8")
    assert arm(root) == []


def test_a_tree_without_gates_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks").mkdir()
    assert arm(tmp_path) == []


def test_every_archived_receipt_is_silent(arm):
    assert arm(ROOT) == []


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_receipt_files_the_proposals_the_round_wrote = "
        "_receipt_files_the_proposals_the_round_wrote_unbound(root)\n"
    ) in source
    assert "a receipt files proposals the round did not write: " in source
    assert arm(_tree(tmp_path)) == []
