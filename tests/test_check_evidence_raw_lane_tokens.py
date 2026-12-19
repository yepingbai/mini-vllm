"""A254 -- a raw sample must report the output-token count of its frozen lane."""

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
    ce.check_raw_lane_tokens(rep, [_repo(tmp_path, files)], counts)
    return rep, counts


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, {})
    assert counts == [0, 0, 0]
    assert rep == []


def test_b8_budget_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [{"out_tokens": 128}]}}})
    assert counts == [1, 1, 0]
    assert rep == []


def test_b1_budget_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"candidate": {"decode_b1": [{"out_tokens": 16}]}}})
    assert counts == [1, 1, 0]


def test_prefill_budget_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"prefill_512": [{"out_tokens": 1}]}}})
    assert counts == [1, 1, 0]


def test_short_b8_sample_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [{"out_tokens": 64}]}}})
    assert counts == [1, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A254-raw-lane-tokens"
    assert rep[0]["level"] == "WARN"


def test_b8_count_in_b1_lane_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b1": [{"out_tokens": 128}]}}})
    assert counts == [1, 0, 1]


def test_message_names_lane_and_budget(tmp_path):
    rep, _ = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [{"out_tokens": 64}]}}})
    assert "decode_b8" in rep[0]["msg"]
    assert "128" in rep[0]["msg"]


def test_message_points_at_the_raw_file(tmp_path):
    rep, _ = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [{"out_tokens": 64}]}}})
    assert rep[0]["path"].endswith(os.path.join("gates", "a", "raw.json"))


def test_missing_field_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [{"wall_s": 4.0}]}}})
    assert counts == [0, 0, 0]
    assert rep == []


def test_unknown_lane_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b32": [{"out_tokens": 999}]}}})
    assert counts == [0, 0, 0]
    assert rep == []


def test_string_count_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [{"out_tokens": "128"}]}}})
    assert counts == [0, 0, 0]


def test_bool_count_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [{"out_tokens": True}]}}})
    assert counts == [0, 0, 0]


def test_samples_counted_apart(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [{"out_tokens": 128},
                                                             {"out_tokens": 8}]}}})
    assert counts == [2, 1, 1]
    assert len(rep) == 1


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_raw_lane_tokens(rep, [str(tmp_path / "nope.json")], counts)
    assert counts == [0, 0, 0]
    assert rep == []
