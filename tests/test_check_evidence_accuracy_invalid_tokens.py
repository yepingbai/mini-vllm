"""A251 -- a certification that publishes invalid_token_ids must publish an empty list."""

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
        with open(d / "accuracy.json", "w", encoding="utf-8") as f:
            json.dump(data, f)
    return str(root / "benchmarks" / "ledger" / "x.json")


def _scan(tmp_path, files):
    rep = []
    counts = []
    ce.check_accuracy_invalid_tokens(rep, [_repo(tmp_path, files)], counts)
    return rep, counts


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, {})
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_empty_list_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"invalid_token_ids": []}})
    assert counts == [1, 1, 0, 0]
    assert rep == []


def test_some_ids_warn(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"invalid_token_ids": [151936]}})
    assert counts == [1, 0, 1, 0]
    assert len(rep) == 1
    assert rep[0]["check"] == "A251-accuracy-invalid-tokens"
    assert rep[0]["level"] == "WARN"


def test_message_names_the_ids(tmp_path):
    rep, _ = _scan(tmp_path, {"a": {"invalid_token_ids": [151936]}})
    assert "151936" in rep[0]["msg"]


def test_message_points_at_the_certificate(tmp_path):
    rep, _ = _scan(tmp_path, {"a": {"invalid_token_ids": [1]}})
    assert rep[0]["path"].endswith(os.path.join("gates", "a", "accuracy.json"))


def test_missing_field_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"passed": 12}})
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_null_is_not_a_list(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"invalid_token_ids": None}})
    assert counts == [1, 0, 0, 1]
    assert len(rep) == 1


def test_string_value_is_not_a_list(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"invalid_token_ids": "[]"}})
    assert counts == [1, 0, 0, 1]


def test_int_value_is_not_a_list(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"invalid_token_ids": 0}})
    assert counts == [1, 0, 0, 1]


def test_empty_string_warns_as_non_list(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"invalid_token_ids": ""}})
    assert counts == [1, 0, 0, 1]


def test_multiple_ids_counted_as_one_warn(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"invalid_token_ids": [1, 2, 3]}})
    assert counts == [1, 0, 1, 0]
    assert len(rep) == 1


def test_each_certificate_judged_alone(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"invalid_token_ids": []}, "b": {"invalid_token_ids": [7]}})
    assert counts == [2, 1, 1, 0]
    assert {r["cycle"] for r in rep} == {"b"}


def test_empty_dict_list_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"invalid_token_ids": []}, "b": {"invalid_token_ids": []}})
    assert counts == [2, 2, 0, 0]
    assert rep == []


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_accuracy_invalid_tokens(rep, [str(tmp_path / "nope.json")], counts)
    assert counts == [0, 0, 0, 0]
    assert rep == []
