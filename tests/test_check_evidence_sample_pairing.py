"""A133: a cell's latency sample and throughput sample must be one run."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

CELL = {"baseline": {"samples": 3, "primary_tok_s_values": [1.0, 2.0, 3.0],
                     "ttft_values": [10.0, 11.0, 12.0]},
        "candidate": {"samples": 2, "primary_tok_s_values": [4.0, 5.0],
                      "ttft_values": [8.0, 9.0]}}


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
    ce.check_sample_pairing(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_two_vectors_of_one_run_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [2, 2, 0]


def test_a_shorter_latency_sample_is_reported(tmp_path):
    cell = {"baseline": {"primary_tok_s_values": [1.0, 2.0, 3.0],
                         "ttft_values": [10.0]}}
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": cell}))
    assert len(rep) == 1
    assert "A133-sample-pairing" in rep[0]["check"]
    assert "3 token-rate sample(s) but 1 latency" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_count_that_does_not_match_the_latency_vector_is_reported(tmp_path):
    cell = {"candidate": {"samples": 8, "primary_tok_s_values": [1.0, 2.0],
                          "ttft_values": [3.0, 4.0]}}
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": cell}))
    assert len(rep) == 1
    assert "samples=8" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_cell_without_a_count_still_compares_the_vectors(tmp_path):
    cell = {"baseline": {"primary_tok_s_values": [1.0, 2.0],
                         "ttft_values": [3.0]}}
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": cell}))
    assert len(rep) == 1
    assert counts == [1, 1, 1]


def test_a_cell_missing_one_vector_makes_no_claim(tmp_path):
    cell = {"baseline": {"samples": 3, "primary_tok_s_values": [1.0, 2.0, 3.0]},
            "candidate": {}}
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": cell}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_empty_vector_pair_is_still_clean(tmp_path):
    cell = {"baseline": {"primary_tok_s_values": [], "ttft_values": []}}
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": cell}))
    assert rep == []
    assert counts == [1, 1, 0]


def test_an_unreadable_comparison_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "001000"
     / "comparison.json").write_text("{nope", encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_one_warning_per_comparison_naming_every_case(tmp_path):
    cell = {"baseline": {"primary_tok_s_values": [1.0, 2.0], "ttft_values": [3.0]}}
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": cell, "decode_b8": cell}))
    assert len(rep) == 1
    assert "decode_b1" in rep[0]["msg"] and "decode_b8" in rep[0]["msg"]
    assert counts == [2, 2, 2]
