"""A filing's ``agent`` must be the agent its ledger row names."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_filing_names_the_agent_its_row_names_unbound


def _round(tmp_path, run="171700-r2"):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    return gate


def _filing(gate, agent):
    (gate / "proposals.json").write_text(json.dumps({"agent": agent}), encoding="utf-8")


def _row(tmp_path, agent, run="171700-r2"):
    path = tmp_path / "benchmarks" / "ledger" / f"{run}.json"
    path.write_text(json.dumps({"agent": agent}), encoding="utf-8")


def test_a_tree_without_gates_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_tree_without_ledger_rows_is_silent(tmp_path):
    gate = _round(tmp_path)
    _filing(gate, "agent1")
    assert ARM(tmp_path) == []


def test_one_agent_on_both_sides_is_silent(tmp_path):
    gate = _round(tmp_path)
    _filing(gate, "agent1")
    _row(tmp_path, "agent1")
    assert ARM(tmp_path) == []


def test_two_different_agents_are_reported(tmp_path):
    gate = _round(tmp_path)
    _filing(gate, "agent1")
    _row(tmp_path, "agent2")
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "agent1" in bad[0] and "agent2" in bad[0]


def test_the_finding_names_the_filing_it_read(tmp_path):
    gate = _round(tmp_path)
    _filing(gate, "agent1")
    _row(tmp_path, "agent2")
    assert "gates/171700-r2/proposals.json" in ARM(tmp_path)[0]


def test_the_finding_names_the_row_it_read(tmp_path):
    gate = _round(tmp_path)
    _filing(gate, "agent1")
    _row(tmp_path, "agent2")
    assert "benchmarks/ledger/171700-r2.json" in ARM(tmp_path)[0]


def test_a_filing_with_no_agent_is_not_judged(tmp_path):
    gate = _round(tmp_path)
    (gate / "proposals.json").write_text(json.dumps({}), encoding="utf-8")
    _row(tmp_path, "agent2")
    assert ARM(tmp_path) == []


def test_a_row_with_no_agent_is_not_judged(tmp_path):
    gate = _round(tmp_path)
    _filing(gate, "agent1")
    (tmp_path / "benchmarks" / "ledger" / "171700-r2.json").write_text(
        json.dumps({"run_id": "171700-r2"}), encoding="utf-8"
    )
    assert ARM(tmp_path) == []


def test_a_blank_agent_is_not_judged(tmp_path):
    gate = _round(tmp_path)
    _filing(gate, "   ")
    _row(tmp_path, "agent2")
    assert ARM(tmp_path) == []


def test_a_blank_row_agent_is_not_judged(tmp_path):
    gate = _round(tmp_path)
    _filing(gate, "agent1")
    _row(tmp_path, "")
    assert ARM(tmp_path) == []


def test_an_agent_that_is_not_text_is_not_judged(tmp_path):
    gate = _round(tmp_path)
    (gate / "proposals.json").write_text(json.dumps({"agent": 3}), encoding="utf-8")
    _row(tmp_path, "agent2")
    assert ARM(tmp_path) == []


def test_a_row_agent_that_is_not_text_is_not_judged(tmp_path):
    gate = _round(tmp_path)
    _filing(gate, "agent1")
    _row(tmp_path, 3)
    assert ARM(tmp_path) == []


def test_surrounding_whitespace_is_not_a_difference(tmp_path):
    gate = _round(tmp_path)
    _filing(gate, "  agent1 ")
    _row(tmp_path, "agent1")
    assert ARM(tmp_path) == []


def test_a_proposals_file_kept_as_prose_is_not_judged(tmp_path):
    gate = _round(tmp_path)
    (gate / "proposals.json").write_text(json.dumps([{"agent": "agent1"}]), encoding="utf-8")
    _row(tmp_path, "agent2")
    assert ARM(tmp_path) == []


def test_a_filing_with_no_row_is_not_judged(tmp_path):
    gate = _round(tmp_path)
    _filing(gate, "agent1")
    assert ARM(tmp_path) == []


def test_two_rounds_are_judged_apart(tmp_path):
    gate = _round(tmp_path)
    _filing(gate, "agent1")
    _row(tmp_path, "agent1")
    other = tmp_path / "benchmarks" / "results" / "gates" / "180001"
    other.mkdir(parents=True, exist_ok=True)
    (other / "proposals.json").write_text(json.dumps({"agent": "agent2"}), encoding="utf-8")
    (tmp_path / "benchmarks" / "ledger" / "180001.json").write_text(
        json.dumps({"agent": "agent3"}), encoding="utf-8"
    )
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "180001" in bad[0]


def test_a_broken_json_file_is_not_judged(tmp_path):
    gate = _round(tmp_path)
    (gate / "proposals.json").write_text("{not json", encoding="utf-8")
    _row(tmp_path, "agent2")
    assert ARM(tmp_path) == []


def test_the_real_archive_is_green(tmp_path):
    assert ARM(ROOT) == []


def test_a_ledger_row_that_is_not_an_object_is_not_judged(tmp_path):
    gate = _round(tmp_path)
    _filing(gate, "agent1")
    (tmp_path / "benchmarks" / "ledger" / "171700-r2.json").write_text(
        json.dumps(["agent2"]), encoding="utf-8"
    )
    assert ARM(tmp_path) == []
