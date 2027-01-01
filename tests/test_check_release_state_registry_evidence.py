"""A gate registry entry has to name evidence its own round holds."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._the_gate_registry_entry_evidence_is_a_file_in_its_own_round_unbound


def _repo(tmp_path, entries, files=(), raw_registry=None):
    results = tmp_path / "benchmarks" / "results"
    gates = results / "gates"
    gates.mkdir(parents=True, exist_ok=True)
    body = raw_registry if raw_registry is not None else json.dumps({"entries": entries})
    (results / "gate_registry.json").write_text(body, encoding="utf-8")
    for rel in files:
        target = gates / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("{}", encoding="utf-8")
    return tmp_path


def test_a_tree_with_no_registry_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_an_unreadable_registry_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, None, raw_registry="{nope")) == []


def test_a_registry_that_is_not_an_object_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, None, raw_registry="[1]")) == []


def test_a_registry_with_no_entries_list_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, None, raw_registry=json.dumps({"count": 0}))) == []


def test_an_empty_registry_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, [])) == []


def test_an_entry_that_is_not_an_object_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, [7])) == []


def test_an_entry_with_no_run_id_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, [{"evidence": "no_gate.json"}])) == []


def test_an_entry_with_no_evidence_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, [{"run_id": "101010"}])) == []


def test_a_placeholder_evidence_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, [{"run_id": "101010", "evidence": "\u2014"}])) == []


def test_a_composite_evidence_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, [{"run_id": "101010", "evidence": "a.json+b.json"}])) == []


def test_evidence_the_round_holds_is_silent(tmp_path):
    entries = [{"run_id": "101010", "evidence": "no_gate.json"}]
    assert ARM(_repo(tmp_path, entries, files=["101010/no_gate.json"])) == []


def test_evidence_the_round_does_not_hold_is_a_break(tmp_path):
    entries = [{"run_id": "101010", "evidence": "no_gate.json"}]
    assert len(ARM(_repo(tmp_path, entries, files=[]))) == 1


def test_the_finding_names_the_registry(tmp_path):
    entries = [{"run_id": "101010", "evidence": "no_gate.json"}]
    assert "benchmarks/results/gate_registry.json" in ARM(_repo(tmp_path, entries))[0]


def test_the_finding_names_the_evidence(tmp_path):
    entries = [{"run_id": "101010", "evidence": "no_gate.json"}]
    assert "'no_gate.json'" in ARM(_repo(tmp_path, entries))[0]


def test_the_finding_names_the_round(tmp_path):
    entries = [{"run_id": "101010", "evidence": "no_gate.json"}]
    assert "101010" in ARM(_repo(tmp_path, entries))[0]


def test_the_finding_names_the_path_it_looked_for(tmp_path):
    entries = [{"run_id": "101010", "evidence": "no_gate.json"}]
    assert "benchmarks/results/gates/101010/no_gate.json" in ARM(_repo(tmp_path, entries))[0]


def test_the_finding_says_the_receipt_is_not_held(tmp_path):
    entries = [{"run_id": "101010", "evidence": "no_gate.json"}]
    assert "does not hold" in ARM(_repo(tmp_path, entries))[0]


def test_evidence_in_another_round_does_not_count(tmp_path):
    entries = [{"run_id": "101010", "evidence": "no_gate.json"}]
    assert len(ARM(_repo(tmp_path, entries, files=["111111/no_gate.json"]))) == 1


def test_each_bad_entry_is_its_own_finding(tmp_path):
    entries = [
        {"run_id": "101010", "evidence": "no_gate.json"},
        {"run_id": "111111", "evidence": "no_gate.json"},
        {"run_id": "121212", "evidence": "no_gate.json"},
    ]
    got = ARM(_repo(tmp_path, entries, files=["111111/no_gate.json"]))
    assert len(got) == 2 and "101010" in got[0] and "121212" in got[1]
