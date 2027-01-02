"""A round's records must declare the same schema_version."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_round_states_one_schema_version_unbound


def _gate(tmp_path, run="143118"):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    return gate


def _write(gate, name, version):
    (gate / name).write_text(json.dumps({"schema_version": version}), encoding="utf-8")


def test_a_tree_without_gates_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_one_record_is_not_judged(tmp_path):
    _write(_gate(tmp_path), "proposals.json", 1)
    assert ARM(tmp_path) == []


def test_two_records_on_one_version_are_silent(tmp_path):
    gate = _gate(tmp_path)
    _write(gate, "proposals.json", 1)
    _write(gate, "proposals_decision.json", 1)
    assert ARM(tmp_path) == []


def test_three_records_on_one_version_are_silent(tmp_path):
    gate = _gate(tmp_path)
    for name in ("proposals.json", "proposals_decision.json", "no_gate.json"):
        _write(gate, name, 1)
    assert ARM(tmp_path) == []


def test_a_verdict_that_states_another_version_is_reported(tmp_path):
    gate = _gate(tmp_path)
    _write(gate, "proposals.json", 1)
    _write(gate, "proposals_decision.json", 1)
    _write(gate, "no_gate.json", 2)
    assert len(ARM(tmp_path)) == 1


def test_the_break_names_the_round(tmp_path):
    gate = _gate(tmp_path, run="150054")
    _write(gate, "proposals.json", 1)
    _write(gate, "gate.json", 2)
    assert "150054" in ARM(tmp_path)[0]


def test_the_break_names_the_other_record(tmp_path):
    gate = _gate(tmp_path)
    _write(gate, "proposals.json", 1)
    _write(gate, "gate.json", 2)
    assert "gate.json" in ARM(tmp_path)[0]


def test_the_break_names_the_other_version(tmp_path):
    gate = _gate(tmp_path)
    _write(gate, "proposals.json", 1)
    _write(gate, "gate.json", 2)
    assert "2" in ARM(tmp_path)[0]


def test_a_decision_that_differs_is_reported(tmp_path):
    gate = _gate(tmp_path)
    _write(gate, "proposals.json", 3)
    _write(gate, "proposals_decision.json", 4)
    assert len(ARM(tmp_path)) == 1


def test_a_gate_verdict_is_read_like_a_no_gate_verdict(tmp_path):
    gate = _gate(tmp_path)
    _write(gate, "proposals_decision.json", 1)
    _write(gate, "gate.json", 2)
    assert len(ARM(tmp_path)) == 1


def test_a_record_without_a_version_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    _write(gate, "proposals.json", 1)
    (gate / "no_gate.json").write_text(json.dumps({"kind": "no_gate"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_version_that_is_not_an_integer_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    _write(gate, "proposals.json", 1)
    (gate / "no_gate.json").write_text(json.dumps({"schema_version": "2"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_boolean_version_is_not_a_version(tmp_path):
    gate = _gate(tmp_path)
    _write(gate, "proposals.json", 1)
    (gate / "no_gate.json").write_text(json.dumps({"schema_version": True}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_an_unreadable_record_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    _write(gate, "proposals.json", 1)
    (gate / "gate.json").write_text("{not json", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_record_that_is_not_an_object_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    _write(gate, "proposals.json", 1)
    (gate / "gate.json").write_text(json.dumps([2]), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_missing_file_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    _write(gate, "proposals.json", 1)
    assert ARM(tmp_path) == []


def test_a_grandfathered_round_is_silent(tmp_path):
    gate = _gate(tmp_path, run="191509")
    _write(gate, "proposals_decision.json", 1)
    _write(gate, "gate.json", 2)
    assert ARM(tmp_path) == []


def test_a_round_that_is_not_the_grandfathered_one_is_reported(tmp_path):
    gate = _gate(tmp_path, run="191510")
    _write(gate, "proposals_decision.json", 1)
    _write(gate, "gate.json", 2)
    assert len(ARM(tmp_path)) == 1


def test_two_rounds_are_judged_apart(tmp_path):
    good = _gate(tmp_path, run="143118")
    _write(good, "proposals.json", 1)
    _write(good, "no_gate.json", 1)
    bad = _gate(tmp_path, run="150054")
    _write(bad, "proposals.json", 1)
    _write(bad, "no_gate.json", 2)
    assert len(ARM(tmp_path)) == 1
