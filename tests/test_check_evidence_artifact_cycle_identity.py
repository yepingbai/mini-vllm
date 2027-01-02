"""A172: a gate artifact names the cycle whose directory files it."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, directory="001001", records=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    gates = repo / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    g = gates / directory
    g.mkdir(parents=True)
    for name, data in (records or {}).items():
        (g / name).write_text(json.dumps(data), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_artifact_cycle_identity(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_record_in_its_own_directory_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, records={
        "no_gate.json": {"cycle": "001001"}}))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_record_naming_another_cycle_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, records={
        "no_gate.json": {"cycle": "002002"}}))
    assert len(rep) == 1
    assert "A172-artifact-cycle-identity" in rep[0]["check"]
    assert "002002" in rep[0]["msg"]
    assert rep[0]["path"].endswith("001001/no_gate.json")
    assert rep[0]["line"]
    assert counts == [1, 1, 1]


def test_a_run_id_with_a_round_suffix_matches_its_directory(tmp_path):
    rep, counts = _scan(_repo(tmp_path, directory="075002-r2", records={
        "no_gate.json": {"run_id": "075002-r2"}}))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_run_id_naming_the_unsuffixed_cycle_elsewhere_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, directory="075002-r2", records={
        "no_gate.json": {"run_id": "075002"}}))
    assert len(rep) == 1
    assert counts == [1, 1, 1]


def test_a_numeric_cycle_counter_is_not_this_arms_claim(tmp_path):
    # older archives state cycle as an integer counter, not a run id
    rep, counts = _scan(_repo(tmp_path, records={"no_gate.json": {"cycle": 7}}))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_timestamp_run_id_is_not_this_arms_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, records={
        "no_gate.json": {"run_id": "2025-08-10T08:10:01"}}))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_record_stating_no_cycle_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, records={
        "no_gate.json": {"decision": "rejected"}}))
    assert rep == []
    assert counts == [1, 0, 0]


def test_both_cycle_and_run_id_are_each_compared(tmp_path):
    rep, counts = _scan(_repo(tmp_path, records={
        "no_gate.json": {"cycle": "001001", "run_id": "002002"}}))
    assert len(rep) == 1
    assert "run_id" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_every_record_in_the_directory_is_read(tmp_path):
    rep, counts = _scan(_repo(tmp_path, records={
        "no_gate.json": {"cycle": "001001"},
        "gate.json": {"cycle": "003003"},
        "proposals_decision.json": {"cycle": "001001"}}))
    assert len(rep) == 1
    assert rep[0]["path"].endswith("gate.json")
    assert counts == [1, 3, 1]


def test_several_drifted_records_are_one_finding(tmp_path):
    rep, counts = _scan(_repo(tmp_path, records={
        "no_gate.json": {"cycle": "002002"},
        "proposals_decision.json": {"cycle": "003003"}}))
    assert len(rep) == 1
    assert counts == [1, 2, 2]


def test_a_gate_directory_holding_no_record_is_counted_but_not_accused(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 0, 0]


def test_an_unreadable_record_does_not_stop_the_scan(tmp_path):
    repo = _repo(tmp_path, records={"no_gate.json": {"cycle": "002002"}})
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    (g / "gate.json").write_text("{not json", encoding="utf-8")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert rep[0]["path"].endswith("no_gate.json")
    assert counts == [1, 1, 1]
