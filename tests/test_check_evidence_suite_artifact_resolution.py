"""A244 -- the artifact a record read its suite from must be the file in its own dir.

``test_suite.artifact`` names the ``pytest.json`` the record's numbers came from. A53
only asks whether that path is declared in ``changed_files`` and A237 only whether the
raw line agrees with the counts, so the pointer itself was never resolved. The arm
requires it to be the ``pytest.json`` beside the record, and that file to exist.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _gate(tmp_path, name="205454", artifact=None, with_file=True):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "ledger.jsonl").write_text("", encoding="utf-8")
    gdir = repo / "benchmarks" / "results" / "gates" / name
    gdir.mkdir(parents=True, exist_ok=True)
    block = {"baseline": 3495, "passed": 3509, "failed": 0, "raw": "3509 passed"}
    if artifact is not None:
        block["artifact"] = artifact
    (gdir / "no_gate.json").write_text(json.dumps({"test_suite": block}), encoding="utf-8")
    if with_file:
        (gdir / "pytest.json").write_text(json.dumps({"passed": 3509}), encoding="utf-8")
    return ledger


def _scan(paths):
    rep, counts = [], []
    ce.check_suite_artifact_resolution(rep, paths, counts)
    return rep, counts


def test_own_pytest_json_resolves(tmp_path):
    ledger = _gate(tmp_path, artifact="benchmarks/results/gates/205454/pytest.json")
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_leading_dot_slash_is_the_same_file(tmp_path):
    ledger = _gate(tmp_path, artifact="./benchmarks/results/gates/205454/pytest.json")
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_trailing_separator_is_the_same_file(tmp_path):
    ledger = _gate(tmp_path, artifact="benchmarks/results/gates/205454/pytest.json/")
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_another_cycles_artifact_is_reported(tmp_path):
    ledger = _gate(tmp_path, artifact="benchmarks/results/gates/204557/pytest.json")
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert rep[0]["check"] == "A244-suite-artifact-resolution"
    assert rep[0]["level"] == "WARN"
    assert "204557" in rep[0]["msg"]
    assert counts == [1, 0, 1, 0]


def test_absolute_path_is_reported(tmp_path):
    ledger = _gate(tmp_path, artifact="/tmp/pytest.json")
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert counts == [1, 0, 1, 0]


def test_bare_filename_is_reported(tmp_path):
    ledger = _gate(tmp_path, artifact="pytest.json")
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert counts == [1, 0, 1, 0]


def test_correct_name_without_the_file_is_reported(tmp_path):
    ledger = _gate(tmp_path, artifact="benchmarks/results/gates/205454/pytest.json", with_file=False)
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert "cannot open" in rep[0]["msg"] or "not in the directory" in rep[0]["msg"]
    assert counts == [1, 0, 0, 1]


def test_record_without_the_field_makes_no_claim(tmp_path):
    ledger = _gate(tmp_path)
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_empty_artifact_string_makes_no_claim(tmp_path):
    ledger = _gate(tmp_path, artifact="   ")
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_non_string_artifact_makes_no_claim(tmp_path):
    ledger = _gate(tmp_path, artifact=7)
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_record_without_test_suite_is_ignored(tmp_path):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "ledger.jsonl").write_text("", encoding="utf-8")
    gdir = repo / "benchmarks" / "results" / "gates" / "205454"
    gdir.mkdir(parents=True, exist_ok=True)
    (gdir / "no_gate.json").write_text(json.dumps({"decision": "rejected"}), encoding="utf-8")
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_unreadable_record_is_skipped(tmp_path):
    ledger = _gate(tmp_path, artifact="benchmarks/results/gates/205454/pytest.json")
    bad = os.path.join(os.path.dirname(os.path.dirname(str(ledger))),
                       "benchmarks", "results", "gates", "205454", "no_gate.json")
    with open(bad, "w", encoding="utf-8") as f:
        f.write("{not json")
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_tree_without_ledger_root_is_silent(tmp_path):
    rep, counts = _scan([str(tmp_path / "nowhere")])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_two_records_are_counted_separately(tmp_path):
    ledger = _gate(tmp_path, name="205454", artifact="benchmarks/results/gates/205454/pytest.json")
    _gate(tmp_path, name="204557", artifact="benchmarks/results/gates/205454/pytest.json")
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert counts == [2, 1, 1, 0]
