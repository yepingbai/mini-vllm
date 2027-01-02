"""A223 -- a row that cites a gate artifact must carry the artifact's perf_index."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _row(tmp_path, run_id, perf_index, artifact="auto", decision="rejected"):
    row = {"run_id": run_id, "decision": decision}
    if perf_index is not None:
        row["perf_index"] = perf_index
    if artifact == "auto":
        row["gate_artifact"] = "benchmarks/results/gates/%s/no_gate.json" % run_id
    elif artifact is not None:
        row["gate_artifact"] = artifact
    _write(tmp_path / "benchmarks" / "ledger" / ("%s.json" % run_id), row)


def _artifact(tmp_path, run_id, perf_index, name="no_gate.json"):
    _write(tmp_path / "benchmarks" / "results" / "gates" / run_id / name,
           {"cycle": run_id, "perf_index": perf_index})


def _scan(tmp_path, ledger=True):
    if ledger:
        (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_row_artifact_perf_index(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_rows_that_carry_their_artifact_number_are_clean(tmp_path):
    _row(tmp_path, "000001", 1.0)
    _artifact(tmp_path, "000001", 1.0)
    _row(tmp_path, "000002", 1.0437)
    _artifact(tmp_path, "000002", 1.0437)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [2, 2, 2, 0]


def test_a_row_that_publishes_another_number_fires(tmp_path):
    _row(tmp_path, "000001", 1.0)
    _artifact(tmp_path, "000001", 1.0)
    _row(tmp_path, "000002", 1.0612)
    _artifact(tmp_path, "000002", 1.0437)
    rep, counts = _scan(tmp_path)
    assert counts == [2, 2, 1, 1]
    assert rep[0]["check"] == "A223-row-artifact-perf-index"
    assert rep[0]["level"] == "WARN"
    assert "perf_index=1.0612" in rep[0]["msg"]
    assert "records 1.0437" in rep[0]["msg"]


def test_accepted_rows_are_bound_too(tmp_path):
    _row(tmp_path, "000001", 1.09, decision="accepted")
    _artifact(tmp_path, "000001", 1.09)
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 1, 0]


def test_a_row_without_a_citation_is_not_counted(tmp_path):
    _row(tmp_path, "000001", 1.0, artifact=None)
    rep, counts = _scan(tmp_path)
    assert counts == [0, 0, 0, 0]


def test_an_erased_artifact_is_left_to_the_pointer_arm(tmp_path):
    _row(tmp_path, "000001", 1.0)
    rep, counts = _scan(tmp_path)
    assert counts == [1, 0, 0, 0]


def test_a_citation_outside_the_archive_is_not_resolved(tmp_path):
    _row(tmp_path, "000001", 1.0, artifact="/tmp/gate000001/comparison.json")
    rep, counts = _scan(tmp_path)
    assert counts == [1, 0, 0, 0]


def test_a_row_that_records_no_number_claims_nothing(tmp_path):
    _row(tmp_path, "000001", None)
    _artifact(tmp_path, "000001", 1.0)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_an_artifact_that_records_no_number_claims_nothing(tmp_path):
    _row(tmp_path, "000001", 1.0)
    _artifact(tmp_path, "000001", None)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_a_boolean_number_is_not_a_perf_index(tmp_path):
    _row(tmp_path, "000001", False)
    _artifact(tmp_path, "000001", True)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_an_unreadable_artifact_is_left_to_the_reader_arms(tmp_path):
    _row(tmp_path, "000001", 1.0)
    (tmp_path / "benchmarks" / "results" / "gates" / "000001").mkdir(parents=True)
    (tmp_path / "benchmarks" / "results" / "gates" / "000001" / "no_gate.json").write_text(
        "{not json", encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_no_ledger_root_means_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, ledger=False)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_float_noise_difference_is_still_the_same_number(tmp_path):
    _row(tmp_path, "000001", 1.0000000000001)
    _artifact(tmp_path, "000001", 1.0)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_the_warning_names_the_row_and_the_artifact(tmp_path):
    _row(tmp_path, "000007", 1.2)
    _artifact(tmp_path, "000007", 1.0)
    rep, _ = _scan(tmp_path)
    assert rep[0]["cycle"] == "000007"
    assert rep[0]["path"].endswith(os.path.join("ledger", "000007.json"))
    assert rep[0]["line"]
    assert "advisory" in rep[0]["msg"]
