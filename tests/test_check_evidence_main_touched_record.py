"""A248 -- main_touched records must swear the branch was never touched."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _repo(tmp_path, records):
    root = tmp_path / "repo"
    (root / "benchmarks" / "ledger").mkdir(parents=True)
    gates = root / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    for name, data in records.items():
        d = gates / name
        d.mkdir()
        with open(d / "no_gate.json", "w", encoding="utf-8") as f:
            json.dump(data, f)
    return str(root / "benchmarks" / "ledger" / "x.json")


def _scan(tmp_path, records):
    rep = []
    counts = []
    ce.check_main_touched_record(rep, [_repo(tmp_path, records)], counts)
    return rep, counts


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, {})
    assert counts == [0, 0, 0]
    assert rep == []


def test_false_flag_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"main_touched": False}})
    assert counts == [1, 1, 0]
    assert rep == []


def test_true_flag_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"main_touched": True}})
    assert counts == [1, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A248-main-touched-record"
    assert rep[0]["level"] == "WARN"


def test_message_names_the_value(tmp_path):
    rep, _ = _scan(tmp_path, {"a": {"main_touched": True}})
    assert "main_touched=True" in rep[0]["msg"]


def test_message_points_at_the_gate_file(tmp_path):
    rep, _ = _scan(tmp_path, {"a": {"main_touched": True}})
    assert rep[0]["path"].endswith(os.path.join("gates", "a", "no_gate.json"))


def test_missing_field_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"kind": "no_gate"}})
    assert counts == [0, 0, 0]
    assert rep == []


def test_null_flag_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"main_touched": None}})
    assert counts == [1, 0, 1]
    assert len(rep) == 1


def test_zero_flag_warns(tmp_path):
    # 0 is falsy but not False; the flag must be the boolean the schema promises.
    rep, counts = _scan(tmp_path, {"a": {"main_touched": 0}})
    assert counts == [1, 0, 1]


def test_string_false_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"main_touched": "false"}})
    assert counts == [1, 0, 1]


def test_counts_mix_clean_and_dirty(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"main_touched": False}, "b": {"main_touched": True},
                                   "c": {"kind": "no_gate"}})
    assert counts == [2, 1, 1]
    assert len(rep) == 1


def test_each_gate_dir_judged_alone(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"main_touched": True}, "b": {"main_touched": True}})
    assert counts == [2, 0, 2]
    assert {r["cycle"] for r in rep} == {"a", "b"}


def test_unreadable_json_is_skipped(tmp_path):
    root = _repo(tmp_path, {"a": {"main_touched": False}})
    bad = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(root))),
                       "results", "gates", "b")
    os.makedirs(bad)
    with open(os.path.join(bad, "no_gate.json"), "w", encoding="utf-8") as f:
        f.write("{not json")
    rep = []
    counts = []
    ce.check_main_touched_record(rep, [root], counts)
    assert counts == [1, 1, 0]
    assert rep == []


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_main_touched_record(rep, [str(tmp_path / "nope.json")], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_missing_gate_root_is_silent(tmp_path):
    root = tmp_path / "repo"
    (root / "benchmarks" / "ledger").mkdir(parents=True)
    rep = []
    counts = []
    ce.check_main_touched_record(rep, [str(root / "benchmarks" / "ledger" / "x.json")], counts)
    assert counts == [0, 0, 0]
    assert rep == []
