"""A173: the suite evidence a gate record names must be the file beside it."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, records=None, extra=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    gates = repo / "benchmarks" / "results" / "gates"
    g = gates / "001001"
    g.mkdir(parents=True)
    (g / "pytest.json").write_text(json.dumps({"passed": 12}), encoding="utf-8")
    for name, data in (records or {}).items():
        (g / name).write_text(json.dumps(data), encoding="utf-8")
    for rel, text in (extra or {}).items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return repo


def _record(stated="benchmarks/results/gates/001001/pytest.json"):
    return {"cycle": "001001", "test_suite": {"artifact": stated}}


def _scan(repo):
    rep, counts = [], []
    ce.check_test_suite_artifact_pointer(
        rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_pointer_to_the_sibling_file_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"no_gate.json": _record()}))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_pointer_to_a_missing_file_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"no_gate.json": _record(
        "benchmarks/results/gates/001001/pytest-missing.json")}))
    assert len(rep) == 1
    assert "A173-test-suite-artifact-pointer" in rep[0]["check"]
    assert "pytest-missing.json" in rep[0]["msg"]
    assert rep[0]["path"].endswith("001001/no_gate.json")
    assert rep[0]["line"]
    assert counts == [1, 1, 1]


def test_a_pointer_into_another_cycle_is_reported(tmp_path):
    rep, counts = _scan(_repo(
        tmp_path, {"no_gate.json": _record("benchmarks/results/gates/002002/pytest.json")},
        {"benchmarks/results/gates/002002/pytest.json": "{}"}))
    assert len(rep) == 1
    assert "another directory" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_gate_record_is_read_too(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"gate.json": _record(
        "benchmarks/results/gates/001001/gone.json")}))
    assert len(rep) == 1
    assert rep[0]["path"].endswith("gate.json")
    assert counts == [1, 1, 1]


def test_a_record_without_a_suite_block_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"no_gate.json": {"cycle": "001001"}}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_empty_pointer_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"no_gate.json": _record("")}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_non_string_pointer_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"no_gate.json": {"test_suite": {"artifact": 7}}}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_suite_block_that_is_not_an_object_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"no_gate.json": {"test_suite": "see README"}}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_the_record_and_the_file_it_names_are_both_required(tmp_path):
    # the pointer names a real file, but not the one beside the record
    rep, counts = _scan(_repo(
        tmp_path, {"no_gate.json": _record("benchmarks/ledger/001001.json")},
        {"benchmarks/ledger/001001.json": "{}"}))
    assert len(rep) == 1
    assert counts == [1, 1, 1]


def test_two_records_are_each_judged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {
        "no_gate.json": _record(),
        "gate.json": _record("benchmarks/results/gates/001001/absent.json")}))
    assert len(rep) == 1
    assert counts == [2, 2, 1]


def test_the_directory_without_a_record_is_not_accused(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_unreadable_record_does_not_stop_the_scan(tmp_path):
    repo = _repo(tmp_path, {"no_gate.json": _record("elsewhere.json")})
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    (g / "gate.json").write_text("{not json", encoding="utf-8")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert rep[0]["path"].endswith("no_gate.json")
    assert counts == [1, 1, 1]
