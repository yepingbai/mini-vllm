"""A252 -- a raw sample's out_tok_s must be its own tokens over its own wall."""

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
    ce.check_raw_sample_rate(rep, [_repo(tmp_path, files)], counts)
    return rep, counts


def _sample(**kw):
    base = dict(wall_s=4.0, out_tokens=128, out_tok_s=32.0)
    base.update(kw)
    return base


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, {})
    assert counts == [0, 0, 0]
    assert rep == []


def test_exact_quotient_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [_sample()]}}})
    assert counts == [1, 1, 0]
    assert rep == []


def test_candidate_side_is_read(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"candidate": {"decode_b1": [_sample()]}}})
    assert counts == [1, 1, 0]


def test_wrong_rate_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [_sample(out_tok_s=99.0)]}}})
    assert counts == [1, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A252-raw-sample-rate"
    assert rep[0]["level"] == "WARN"


def test_message_names_the_quotient(tmp_path):
    rep, _ = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [_sample(out_tok_s=99.0)]}}})
    assert "32.0" in rep[0]["msg"]
    assert "99.0" in rep[0]["msg"]


def test_message_points_at_the_raw_file(tmp_path):
    rep, _ = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [_sample(out_tok_s=1.0)]}}})
    assert rep[0]["path"].endswith(os.path.join("gates", "a", "raw.json"))


def test_missing_rate_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [{"wall_s": 4.0, "out_tokens": 128}]}}})
    assert counts == [0, 0, 0]
    assert rep == []


def test_missing_tokens_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [{"wall_s": 4.0, "out_tok_s": 32.0}]}}})
    assert counts == [0, 0, 0]


def test_zero_wall_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [_sample(wall_s=0, out_tokens=0, out_tok_s=0.0)]}}})
    assert counts == [0, 0, 0]
    assert rep == []


def test_string_numbers_make_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [_sample(out_tok_s="32.0")]}}})
    assert counts == [0, 0, 0]


def test_lanes_judged_alone(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [_sample()],
                                                    "prefill_512": [_sample(out_tok_s=1.0)]}}})
    assert counts == [2, 1, 1]
    assert len(rep) == 1
    assert "prefill_512" in rep[0]["msg"]


def test_multiple_samples_counted_apart(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [_sample(), _sample(out_tok_s=1.0)]}}})
    assert counts == [2, 1, 1]


def test_two_directories_judged_apart(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"baseline": {"decode_b8": [_sample(out_tok_s=1.0)]}},
                                   "b": {"baseline": {"decode_b8": [_sample()]}}})
    assert counts == [2, 1, 1]
    assert {r["cycle"] for r in rep} == {"a"}


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_raw_sample_rate(rep, [str(tmp_path / "nope.json")], counts)
    assert counts == [0, 0, 0]
    assert rep == []
