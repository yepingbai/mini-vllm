"""A128: the statistic the gate compares must be the median of its sample."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

CELL = {"baseline": {"primary_tok_s": 3.0, "primary_tok_s_values": [1.0, 3.0, 8.0]},
        "candidate": {"primary_tok_s": 4.0, "primary_tok_s_values": [2.0, 4.0, 9.0]}}


def _repo(tmp_path, metrics=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    gates = repo / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    d = gates / "001000"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(
        json.dumps({"metrics": {"decode_b1": CELL} if metrics is None else metrics}),
        encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_primary_statistic(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_scalar_that_is_the_median_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [2, 2, 0]


def test_a_scalar_that_is_the_mean_is_reported(tmp_path):
    cell = {"baseline": {"primary_tok_s": 4.0,
                         "primary_tok_s_values": [1.0, 3.0, 8.0]}}
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": cell}))
    assert len(rep) == 1
    assert "A128-primary-statistic" in rep[0]["check"]
    assert "baseline" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_an_even_sample_uses_the_middle_pair(tmp_path):
    cell = {"candidate": {"primary_tok_s": 3.5,
                          "primary_tok_s_values": [1.0, 3.0, 4.0, 9.0]}}
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": cell}))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_single_sample_is_its_own_median(tmp_path):
    cell = {"baseline": {"primary_tok_s": 7.0, "primary_tok_s_values": [7.0]}}
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": cell}))
    assert rep == []
    assert counts == [1, 1, 0]


def test_an_arm_without_a_sample_makes_no_claim(tmp_path):
    cell = {"baseline": {"primary_tok_s": 4.0}, "candidate": {}}
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": cell}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_non_numeric_scalar_makes_no_claim(tmp_path):
    cell = {"baseline": {"primary_tok_s": "4.0",
                         "primary_tok_s_values": [4.0, 4.0]}}
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": cell}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_unreadable_comparison_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "001000"
     / "comparison.json").write_text("{nope", encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_one_warning_per_comparison_naming_every_case(tmp_path):
    cell = {"baseline": {"primary_tok_s": 99.0,
                         "primary_tok_s_values": [1.0, 3.0, 8.0]}}
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": cell, "decode_b8": cell}))
    assert len(rep) == 1
    assert "decode_b1" in rep[0]["msg"] and "decode_b8" in rep[0]["msg"]
    assert counts == [2, 0, 2]
