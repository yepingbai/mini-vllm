"""A250 -- a suite artifact's run_id must resolve to the gate directory it sits in."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _repo(tmp_path, files):
    root = tmp_path / "repo"
    (root / "benchmarks" / "ledger").mkdir(parents=True)
    gates = root / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    for name, data in files.items():
        d = gates / name
        d.mkdir()
        with open(d / "pytest.json", "w", encoding="utf-8") as f:
            json.dump(data, f)
    return str(root / "benchmarks" / "ledger" / "x.json")


def _scan(tmp_path, files):
    rep = []
    counts = []
    ce.check_suite_run_id_identity(rep, [_repo(tmp_path, files)], counts)
    return rep, counts


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, {})
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_matching_text_id_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"000002": {"run_id": "000002"}})
    assert counts == [1, 1, 0, 0]
    assert rep == []


def test_matching_int_id_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"234625": {"run_id": 234625}})
    assert counts == [1, 1, 0, 0]
    assert rep == []


def test_zero_padding_is_not_a_mismatch(tmp_path):
    rep, counts = _scan(tmp_path, {"000002": {"run_id": 2}})
    assert counts == [1, 1, 0, 0]
    assert rep == []


def test_padded_id_against_unpadded_dir_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"2": {"run_id": "000002"}})
    assert counts == [1, 1, 0, 0]
    assert rep == []


def test_other_cycle_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"234625": {"run_id": 235159}})
    assert counts == [1, 0, 1, 0]
    assert len(rep) == 1
    assert rep[0]["check"] == "A250-suite-run-id-identity"
    assert rep[0]["level"] == "WARN"


def test_message_names_both_cycles(tmp_path):
    rep, _ = _scan(tmp_path, {"234625": {"run_id": 235159}})
    assert "235159" in rep[0]["msg"]
    assert "234625" in rep[0]["msg"]


def test_message_points_at_the_artifact(tmp_path):
    rep, _ = _scan(tmp_path, {"234625": {"run_id": 235159}})
    assert rep[0]["path"].endswith(os.path.join("gates", "234625", "pytest.json"))


def test_missing_field_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"234625": {"passed": 10}})
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_empty_string_is_not_an_id(tmp_path):
    rep, counts = _scan(tmp_path, {"234625": {"run_id": ""}})
    assert counts == [1, 0, 0, 1]
    assert len(rep) == 1


def test_null_is_not_an_id(tmp_path):
    rep, counts = _scan(tmp_path, {"234625": {"run_id": None}})
    assert counts == [1, 0, 0, 1]


def test_bool_is_not_an_id(tmp_path):
    rep, counts = _scan(tmp_path, {"234625": {"run_id": True}})
    assert counts == [1, 0, 0, 1]


def test_each_artifact_judged_alone(tmp_path):
    rep, counts = _scan(tmp_path, {"a1": {"run_id": "a1"}, "a2": {"run_id": "zz"}})
    assert counts == [2, 1, 1, 0]
    assert {r["cycle"] for r in rep} == {"a2"}


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_suite_run_id_identity(rep, [str(tmp_path / "nope.json")], counts)
    assert counts == [0, 0, 0, 0]
    assert rep == []
