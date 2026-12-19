"""A148: a case's pooled block must state the ratio its case is judged on."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

SIDE = {"out_tok_s": 1.0, "decode_tok_s": 2.0, "primary_tok_s": 2.0,
        "primary_tok_s_values": [2.0], "primary_tok_s_cv": 0.0,
        "ttft_p50_ms": 3.0, "ttft_values": [3.0], "ttft_cv": 0.0, "samples": 1}


def _block(case, ratio=1.05, side=None, drop_ratio=False, ratio_value=None):
    key = ce.A148_CASE_RATIO[case]
    out = {"baseline": dict(side or SIDE), "candidate": dict(side or SIDE)}
    if not drop_ratio:
        out[key] = ratio if ratio_value is None else ratio_value
    return out


def _repo(tmp_path, blocks=None, sub="repo"):
    repo = tmp_path / sub
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    d = repo / "benchmarks" / "results" / "gates" / "001001"
    d.mkdir(parents=True)
    metrics = blocks if blocks is not None else {
        "decode_b1": _block("decode_b1"),
        "decode_b8": _block("decode_b8"),
        "prefill_512": _block("prefill_512"),
    }
    (d / "comparison.json").write_text(
        json.dumps({"metrics": metrics}), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_comparison_metric_shape(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_well_formed_comparison_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [3, 3, 0]


def test_a_decode_block_using_the_prefill_ratio_key_is_reported(tmp_path):
    bad = {"decode_b1": {"baseline": dict(SIDE), "candidate": dict(SIDE),
                         "ratio_ttft_base_over_candidate": 1.05}}
    rep, counts = _scan(_repo(tmp_path, blocks={"decode_b1": bad["decode_b1"]}))
    assert len(rep) == 1
    assert "A148-comparison-metric-shape" in rep[0]["check"]
    assert "ratio_tok_s" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_block_without_its_ratio_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, blocks={
        "prefill_512": _block("prefill_512", drop_ratio=True)}))
    assert "ratio_ttft_base_over_candidate" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_negative_ratio_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, blocks={
        "decode_b8": _block("decode_b8", ratio=-0.5)}))
    assert "ratio_tok_s" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_side_that_is_not_a_block_is_reported(tmp_path):
    block = _block("decode_b1")
    block["candidate"] = 1.0
    rep, counts = _scan(_repo(tmp_path, blocks={"decode_b1": block}))
    assert "candidate is not a block" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_sides_that_disagree_are_reported(tmp_path):
    short = dict(SIDE)
    short.pop("ttft_cv")
    block = {"baseline": dict(SIDE), "candidate": short, "ratio_tok_s": 1.05}
    rep, counts = _scan(_repo(tmp_path, blocks={"decode_b1": block}))
    assert "ttft_cv" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_side_without_samples_is_reported(tmp_path):
    side = dict(SIDE)
    side["samples"] = 0
    rep, counts = _scan(_repo(tmp_path, blocks={
        "decode_b1": _block("decode_b1", side=side)}))
    assert "samples=0" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_comparison_without_metrics_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "001001" / "comparison.json").write_text(
        json.dumps({"kind": "gate"}), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]
