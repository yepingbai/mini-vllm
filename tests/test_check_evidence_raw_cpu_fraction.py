"""A253 -- a raw sample's cpu_util must be a fraction of the machine, in [0, 1]."""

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
        with open(d / "raw.json", "w", encoding="utf-8") as f:
            json.dump(data, f)
    return str(root / "benchmarks" / "ledger" / "x.json")


def _scan(tmp_path, files):
    rep = []
    counts = []
    ce.check_raw_cpu_fraction(rep, [_repo(tmp_path, files)], counts)
    return rep, counts


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, {})
    assert counts == [0, 0, 0]
    assert rep == []


def test_fraction_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [{"cpu_util": 0.399}]}}})
    assert counts == [1, 1, 0]
    assert rep == []


def test_candidate_side_is_read(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"candidate": {"decode_b1": [{"cpu_util": 0.5}]}}})
    assert counts == [1, 1, 0]


def test_zero_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [{"cpu_util": 0}]}}})
    assert counts == [1, 1, 0]


def test_one_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [{"cpu_util": 1.0}]}}})
    assert counts == [1, 1, 0]


def test_above_one_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [{"cpu_util": 3.9}]}}})
    assert counts == [1, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A253-raw-cpu-fraction"
    assert rep[0]["level"] == "WARN"


def test_negative_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [{"cpu_util": -0.1}]}}})
    assert counts == [1, 0, 1]


def test_message_names_the_value(tmp_path):
    rep, _ = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [{"cpu_util": 3.9}]}}})
    assert "3.9" in rep[0]["msg"]


def test_message_points_at_the_raw_file(tmp_path):
    rep, _ = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [{"cpu_util": 3.9}]}}})
    assert rep[0]["path"].endswith(os.path.join("gates", "a", "raw.json"))


def test_missing_field_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [{"wall_s": 4.0}]}}})
    assert counts == [0, 0, 0]
    assert rep == []


def test_string_value_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [{"cpu_util": "0.4"}]}}})
    assert counts == [1, 0, 1]


def test_null_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [{"cpu_util": None}]}}})
    assert counts == [1, 0, 1]


def test_lanes_judged_alone(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [{"cpu_util": 0.2}],
                                                    "prefill_512": [{"cpu_util": 2.0}]}}})
    assert counts == [2, 1, 1]
    assert "prefill_512" in rep[0]["msg"]


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_raw_cpu_fraction(rep, [str(tmp_path / "nope.json")], counts)
    assert counts == [0, 0, 0]
    assert rep == []
