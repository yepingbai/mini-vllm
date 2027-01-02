"""A233 -- a row's gate_duration_s must be the wall its gate artifact froze."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _row(tmp_path, cycle, wall="skip", cited="auto"):
    data = {"run_id": cycle, "decision": "rejected"}
    if wall != "skip":
        data["gate_duration_s"] = wall
    if cited == "auto":
        data["gate_artifact"] = "benchmarks/results/gates/%s/comparison.json" % cycle
    elif cited is not None:
        data["gate_artifact"] = cited
    path = tmp_path / "benchmarks" / "ledger" / ("%s.json" % cycle)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _artifact(tmp_path, cycle, wall="skip", payload="auto"):
    path = tmp_path / "benchmarks" / "results" / "gates" / cycle / "comparison.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if payload != "auto":
        path.write_text(payload, encoding="utf-8")
        return path
    data = {"cycle": cycle, "perf_index": 1.03}
    if wall != "skip":
        data["duration_s"] = wall
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _scan(tmp_path, ledger=True):
    if ledger:
        (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_row_gate_duration(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_row_quoting_its_artifact_wall_is_clean(tmp_path):
    _row(tmp_path, "191004", 42.5)
    _artifact(tmp_path, "191004", 42.5)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0, 0]


def test_a_row_publishing_another_wall_warns(tmp_path):
    _row(tmp_path, "191004", 42.5)
    _artifact(tmp_path, "191004", 51.0)
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 1, 0, 1, 0]
    assert rep[0]["level"] == "WARN"


def test_a_row_without_a_wall_makes_no_claim(tmp_path):
    _row(tmp_path, "191004")
    _artifact(tmp_path, "191004", 42.5)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_a_row_citing_an_absent_artifact_makes_no_claim(tmp_path):
    _row(tmp_path, "191004", 42.5)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0, 1]


def test_an_artifact_recording_no_wall_makes_no_claim(tmp_path):
    _row(tmp_path, "191004", 42.5)
    _artifact(tmp_path, "191004")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0, 1]


def test_an_absolute_artifact_path_makes_no_claim(tmp_path):
    _row(tmp_path, "191004", 42.5, cited="/data/home/x/benchmarks/results/gates/191004/comparison.json")
    _artifact(tmp_path, "191004", 42.5)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0, 1]


def test_a_citation_that_is_not_json_makes_no_claim(tmp_path):
    _row(tmp_path, "191004", 42.5, cited="benchmarks/results/gates/191004/no_gate.json")
    _artifact(tmp_path, "191004", 42.5)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0, 1]


def test_a_citation_that_is_not_a_string_makes_no_claim(tmp_path):
    _row(tmp_path, "191004", 42.5, cited={"path": "comparison.json"})
    _artifact(tmp_path, "191004", 42.5)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0, 1]


def test_a_non_numeric_wall_makes_no_claim(tmp_path):
    _row(tmp_path, "191004", "42.5")
    _artifact(tmp_path, "191004", 42.5)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_the_warning_names_the_row_and_both_numbers(tmp_path):
    _row(tmp_path, "182254", 42.5)
    _artifact(tmp_path, "182254", 51.0)
    rep, _ = _scan(tmp_path)
    assert "182254" in rep[0]["msg"]
    assert "42.5" in rep[0]["msg"]
    assert "51.0" in rep[0]["msg"]


def test_a_rounding_level_drift_is_accepted(tmp_path):
    _row(tmp_path, "191004", 42.5000000001)
    _artifact(tmp_path, "191004", 42.5)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0, 0]


def test_a_real_drift_beyond_tolerance_warns(tmp_path):
    _row(tmp_path, "191004", 42.500001)
    _artifact(tmp_path, "191004", 42.5)
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 1, 0, 1, 0]


def test_a_broken_artifact_payload_makes_no_claim(tmp_path):
    _row(tmp_path, "191004", 42.5)
    _artifact(tmp_path, "191004", payload="{not json")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0, 1]


def test_only_the_drifting_row_of_two_warns(tmp_path):
    _row(tmp_path, "191004", 42.5)
    _artifact(tmp_path, "191004", 42.5)
    _row(tmp_path, "192004", 60.0)
    _artifact(tmp_path, "192004", 61.0)
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert "192004" in rep[0]["msg"]
    assert counts == [2, 2, 1, 1, 0]
