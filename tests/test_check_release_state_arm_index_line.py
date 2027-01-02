"""A round's proposals filing must name the branch its own ledger row names."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._the_proposal_filing_names_the_branch_its_row_names_unbound


def _repo(tmp_path, filed="bench-dev-improved-101010-agent1", recorded="bench-dev-improved-101010-agent1",
          raw_filing=None, raw_row=None, run="101010"):
    gates = tmp_path / "benchmarks" / "results" / "gates" / run
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "proposals.json").write_text(
        raw_filing if raw_filing is not None else json.dumps({"branch": filed, "cycle": run}),
        encoding="utf-8",
    )
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(
        raw_row if raw_row is not None else json.dumps({"branch": recorded, "run_id": run}),
        encoding="utf-8",
    )
    return tmp_path


def test_a_tree_with_no_gates_is_silent(tmp_path):
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    assert ARM(tmp_path) == []


def test_a_tree_with_no_ledger_is_silent(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "101010"
    gates.mkdir(parents=True)
    (gates / "proposals.json").write_text(json.dumps({"branch": "b"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_an_unreadable_filing_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, raw_filing="{nope")) == []


def test_an_unreadable_row_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, raw_row="{nope")) == []


def test_a_filing_that_is_not_an_object_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, raw_filing="[1]")) == []


def test_a_row_that_is_not_an_object_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, raw_row="[1]")) == []


def test_a_filing_with_no_branch_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, raw_filing=json.dumps({"cycle": "101010"}))) == []


def test_a_row_with_no_branch_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, raw_row=json.dumps({"run_id": "101010"}))) == []


def test_a_blank_branch_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, filed="  ")) == []


def test_a_branch_that_is_not_a_string_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, filed=7)) == []


def test_one_matching_round_is_silent(tmp_path):
    assert ARM(_repo(tmp_path)) == []


def test_a_round_with_no_ledger_row_is_silent(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "ledger" / "101010.json").unlink()
    assert ARM(repo) == []


def test_two_branches_apart_are_one_break(tmp_path):
    assert len(ARM(_repo(tmp_path, recorded="bench-dev-improved-101010-agent2"))) == 1


def test_two_rounds_each_off_are_two_breaks(tmp_path):
    repo = _repo(tmp_path, filed="c", recorded="d")
    gates = repo / "benchmarks" / "results" / "gates" / "111111"
    gates.mkdir(parents=True)
    (gates / "proposals.json").write_text(json.dumps({"branch": "a"}), encoding="utf-8")
    (repo / "benchmarks" / "ledger" / "111111.json").write_text(json.dumps({"branch": "b"}), encoding="utf-8")
    assert len(ARM(repo)) == 2


def test_the_finding_names_the_filing(tmp_path):
    finding = ARM(_repo(tmp_path, recorded="other"))[0]
    assert "benchmarks/results/gates/101010/proposals.json" in finding


def test_the_finding_names_the_row(tmp_path):
    finding = ARM(_repo(tmp_path, recorded="other"))[0]
    assert "benchmarks/ledger/101010.json" in finding


def test_the_finding_names_both_branches(tmp_path):
    finding = ARM(_repo(tmp_path, filed="one", recorded="two"))[0]
    assert "'one'" in finding and "'two'" in finding


def test_surrounding_space_is_not_a_disagreement(tmp_path):
    assert ARM(_repo(tmp_path, filed=" same ", recorded="same")) == []


def test_a_round_with_no_filing_is_silent(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "101010" / "proposals.json").unlink()
    assert ARM(repo) == []
