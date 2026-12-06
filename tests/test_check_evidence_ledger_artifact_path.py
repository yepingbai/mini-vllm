"""A314 -- the evidence a ledger row cites must be a file inside the repository."""

import json
import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _repo(tmp_path, rows, files=(), raw=None, name="repo"):
    root = tmp_path / name
    ledger = root / "benchmarks" / "ledger"
    gate = root / "benchmarks" / "results" / "gates" / "102101"
    ledger.mkdir(parents=True, exist_ok=True)
    gate.mkdir(parents=True, exist_ok=True)
    for run, artifact in rows.items():
        body = {"run_id": run}
        if artifact is not None:
            body["gate_artifact"] = artifact
        (ledger / (run + ".json")).write_text(json.dumps(body), encoding="utf-8")
    for rel in files:
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("{}", encoding="utf-8")
    for filename, text in (raw or {}).items():
        (ledger / filename).write_text(text, encoding="utf-8")
    return str(ledger / "x.json")


def _scan(tmp_path, rows, files=(), raw=None, counts=None, name="repo"):
    path = _repo(tmp_path, rows, files, raw, name)
    rep = []
    counts = counts if counts is not None else []
    ce.check_ledger_artifact_path(rep, [path], counts)
    return rep, counts


IN = "benchmarks/results/gates/102101/comparison.json"


def test_a_row_citing_an_in_tree_artifact_that_exists_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"102101": IN}, [IN])
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_row_citing_an_artifact_under_tmp_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"124848": "/tmp/gate124848/comparison.json"})
    assert counts == [1, 1, 1]
    assert [r["check"] for r in rep] == ["A314-ledger-artifact-path"]


def test_an_outside_path_is_told_apart_from_a_missing_one(tmp_path):
    rep, _ = _scan(tmp_path, {"124848": "/tmp/gate124848/comparison.json"})
    assert "outside the repository" in rep[0]["msg"]


def test_an_in_tree_path_that_does_not_exist_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"102101": IN})
    assert counts == [1, 1, 1]
    assert "not a file in the repository" in rep[0]["msg"]


def test_a_parent_relative_path_counts_as_outside(tmp_path):
    rep, counts = _scan(tmp_path, {"102101": "../elsewhere/comparison.json"})
    assert counts == [1, 1, 1]
    assert "outside the repository" in rep[0]["msg"]


def test_the_warning_is_a_warning_not_an_error(tmp_path):
    rep, _ = _scan(tmp_path, {"124848": "/tmp/gate124848/comparison.json"})
    assert [r["level"] for r in rep] == ["WARN"]


def test_the_message_names_the_row_and_the_path(tmp_path):
    rep, _ = _scan(tmp_path, {"124848": "/tmp/gate124848/comparison.json"})
    assert "124848" in rep[0]["msg"]
    assert "/tmp/gate124848/comparison.json" in rep[0]["msg"]


def test_the_warning_points_at_the_row_file(tmp_path):
    rep, _ = _scan(tmp_path, {"124848": "/tmp/gate124848/comparison.json"})
    assert rep[0]["path"].endswith(os.path.join("ledger", "124848.json"))
    assert rep[0]["line"] == ""


def test_a_row_without_a_gate_artifact_is_read_but_not_named(tmp_path):
    rep, counts = _scan(tmp_path, {"102101": None})
    assert counts == [1, 0, 0]
    assert rep == []


def test_an_empty_artifact_string_is_not_named(tmp_path):
    rep, counts = _scan(tmp_path, {"102101": ""})
    assert counts == [1, 0, 0]
    assert rep == []


def test_only_the_outside_row_of_two_warns(tmp_path):
    rows = {"102101": IN, "124848": "/tmp/gate124848/comparison.json"}
    rep, counts = _scan(tmp_path, rows, [IN])
    assert counts == [2, 2, 1]
    assert len(rep) == 1


def test_an_erased_ledger_cannot_crash_the_arm(tmp_path):
    path = _repo(tmp_path, {"102101": IN}, [IN])
    shutil.rmtree(os.path.dirname(path))
    rep, counts = [], []
    ce.check_ledger_artifact_path(rep, [path], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_corrupt_row_is_skipped_not_counted(tmp_path):
    rep, counts = _scan(tmp_path, {"102101": IN}, [IN], raw={"103004.json": "{not json"})
    assert counts == [1, 1, 0]
    assert rep == []


def test_the_counts_are_written_into_the_given_list(tmp_path):
    counts = []
    _scan(tmp_path, {"124848": "/tmp/gate124848/comparison.json"}, counts=counts)
    assert counts == [1, 1, 1]
