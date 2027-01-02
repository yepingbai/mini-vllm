"""A134: a cell's stored ratio must be the ratio of the arms beside it."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

CELLS = {"decode_b1": {"baseline": {"primary_tok_s": 10.0},
                       "candidate": {"primary_tok_s": 12.0},
                       "ratio_tok_s": 1.2},
         "prefill_512": {"baseline": {"ttft_p50_ms": 200.0},
                         "candidate": {"ttft_p50_ms": 100.0},
                         "ratio_ttft_base_over_candidate": 2.0}}


def _repo(tmp_path, metrics=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    gates = repo / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    d = gates / "001000"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(
        json.dumps({"metrics": CELLS if metrics is None else metrics}), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_cell_ratio(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_ratios_that_follow_from_the_arms_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [2, 2, 0]


def test_a_decode_ratio_that_does_not_follow_is_reported(tmp_path):
    cell = dict(CELLS["decode_b1"], ratio_tok_s=1.5)
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": cell}))
    assert len(rep) == 1
    assert "A134-cell-ratio" in rep[0]["check"]
    assert "ratio_tok_s" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_the_prefill_ratio_is_latency_base_over_candidate(tmp_path):
    cell = dict(CELLS["prefill_512"], ratio_ttft_base_over_candidate=0.5)
    rep, counts = _scan(_repo(tmp_path, {"prefill_512": cell}))
    assert len(rep) == 1
    assert "ratio_ttft_base_over_candidate" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_cell_without_a_ratio_makes_no_claim(tmp_path):
    cell = {"baseline": {"primary_tok_s": 10.0}, "candidate": {"primary_tok_s": 12.0}}
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": cell}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_cell_missing_an_arm_makes_no_claim(tmp_path):
    cell = {"baseline": {"primary_tok_s": 10.0}, "ratio_tok_s": 1.2}
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": cell}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_zero_arm_makes_no_claim(tmp_path):
    cell = {"baseline": {"primary_tok_s": 0.0}, "candidate": {"primary_tok_s": 12.0},
            "ratio_tok_s": 1.2}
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
    bad = dict(CELLS["decode_b1"], ratio_tok_s=1.5)
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": bad, "decode_b8": bad}))
    assert len(rep) == 1
    assert "decode_b1" in rep[0]["msg"] and "decode_b8" in rep[0]["msg"]
    assert counts == [2, 2, 2]
