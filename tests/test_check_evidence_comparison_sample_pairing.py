"""A155: a pooled side must hold as many measurements as it claims samples."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _side(samples=4, primary=None, ttft=None):
    n = samples if isinstance(samples, int) else 4
    return {"out_tok_s": 1.0, "decode_tok_s": 1.0, "primary_tok_s": 1.0,
            "primary_tok_s_values": primary if primary is not None else [1.0] * n,
            "primary_tok_s_cv": 0.01, "ttft_p50_ms": 1.0,
            "ttft_values": ttft if ttft is not None else [1.0] * n,
            "ttft_cv": 0.01, "samples": samples}


def _block(base=None, cand=None):
    return {"ratio_tok_s": 1.0,
            "baseline": _side() if base is None else base,
            "candidate": _side() if cand is None else cand}


def _repo(tmp_path, blocks=None, sub="repo"):
    repo = tmp_path / sub
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    g.mkdir(parents=True)
    metrics = {"decode_b1": _block()} if blocks is None else blocks
    (g / "comparison.json").write_text(
        json.dumps({"kind": "gate", "run_id": "001001", "metrics": metrics}),
        encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_comparison_sample_pairing(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_agreeing_sides_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 5, 0]


def test_a_short_primary_vector_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": _block(base=_side(primary=[1.0] * 3))}))
    assert len(rep) == 1
    assert "A155-comparison-sample-pairing" in rep[0]["check"]
    assert "primary_tok_s_values holds 3" in rep[0]["msg"]
    assert counts == [1, 5, 1]


def test_a_short_ttft_vector_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": _block(cand=_side(ttft=[1.0] * 2))}))
    assert len(rep) == 1
    assert "ttft_values holds 2" in rep[0]["msg"]
    assert counts == [1, 5, 1]


def test_a_long_vector_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": _block(base=_side(primary=[1.0] * 5))}))
    assert len(rep) == 1
    assert counts == [1, 5, 1]


def test_unequal_sample_counts_between_sides_are_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": _block(cand=_side(samples=3))}))
    assert len(rep) == 1
    assert "baseline samples=4 against candidate samples=3" in rep[0]["msg"]
    assert counts == [1, 5, 1]


def test_both_defects_are_reported(tmp_path):
    bad = _side(samples=3, primary=[1.0] * 2)
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": _block(cand=bad)}))
    assert len(rep) == 2
    assert counts == [1, 5, 2]


def test_a_block_without_a_candidate_is_judged_on_the_one_side(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": {"ratio_tok_s": 1.0,
                                                      "baseline": _side()}}))
    assert rep == []
    assert counts == [1, 2, 0]


def test_a_non_integer_sample_count_skips_the_pair(tmp_path):
    side = _side()
    side["samples"] = "4"
    rep, counts = _scan(_repo(tmp_path, {"decode_b1": _block(base=side)}))
    assert rep == []
    assert counts == [1, 2, 0]


def test_a_file_without_metrics_is_not_read(tmp_path):
    repo = _repo(tmp_path)
    g = repo / "benchmarks" / "results" / "gates" / "001001" / "comparison.json"
    g.write_text(json.dumps({"kind": "gate"}), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]
