"""A158: a decode arm's overall rate may not beat its decode-phase rate."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, case="decode_b8", sides=None, sub="repo"):
    repo = tmp_path / sub
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    g.mkdir(parents=True)
    sides = sides or {"baseline": (60.0, 100.0), "candidate": (61.0, 101.0)}
    block = {side: {"out_tok_s": pair[0], "decode_tok_s": pair[1]}
             for side, pair in sides.items()}
    data = {"kind": "gate", "run_id": "001001", "passed": True,
            "metrics": {case: block}}
    (g / "comparison.json").write_text(json.dumps(data), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_decode_overall_rate(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_an_ordered_pair_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 2, 0]


def test_equal_rates_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, sides={"baseline": (80.0, 80.0),
                                               "candidate": (81.0, 81.0)}))
    assert rep == []
    assert counts == [1, 2, 0]


def test_a_swapped_pair_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, sides={"baseline": (100.0, 60.0),
                                               "candidate": (61.0, 101.0)}))
    assert len(rep) == 1
    assert "A158-decode-overall-rate" in rep[0]["check"]
    assert "100.0" in rep[0]["msg"] and "60.0" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_a_zero_rate_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, sides={"baseline": (0.0, 60.0),
                                               "candidate": (61.0, 101.0)}))
    assert len(rep) == 1
    assert "positive" in rep[0]["msg"]
    assert counts[2] == 1


def test_a_negative_rate_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, sides={"baseline": (-5.0, 60.0),
                                               "candidate": (61.0, 101.0)}))
    assert len(rep) == 1
    assert counts[2] == 1


def test_prefill_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, case="prefill_512"))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_side_without_both_rates_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    path = repo / "benchmarks" / "results" / "gates" / "001001" / "comparison.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["metrics"]["decode_b8"]["candidate"] = {"out_tok_s": 61.0}
    path.write_text(json.dumps(data), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_file_without_metrics_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    path = repo / "benchmarks" / "results" / "gates" / "001001" / "comparison.json"
    path.write_text(json.dumps({"kind": "gate", "passed": True}), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_the_finding_cites_the_metrics_location(tmp_path):
    rep, _ = _scan(_repo(tmp_path, sides={"baseline": (100.0, 60.0),
                                          "candidate": (61.0, 101.0)}))
    assert rep[0]["path"].endswith("comparison.json")
    assert rep[0]["line"]
